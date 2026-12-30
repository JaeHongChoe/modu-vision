"""Project recipes, paired restoration jobs, and original-linked previews."""

import base64
from contextvars import copy_context
import io
import json
import logging
import os
from pathlib import Path
import shutil
import subprocess
import threading
import time
from tempfile import TemporaryDirectory
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Request
from PIL import Image, ImageOps, PngImagePlugin

from backend.assistant.catalogue import policy
from backend.engine import enhancement_assets as assets
from backend.engine.enhancement_runtime import LEARNED, Processor
from backend.engine.enhancement_train import DEGRADATION_VERSION
from backend.engine.process_isolation import session_isolation
from backend.engine.runtime_deadline import _terminate_owned
from . import duplicate_labels, routes, store
from .enhancement_options import EnhancementRecipe, ResolvedEnhancementRecipe, Strict, RestorationTraining
from .errors import ApiV2Error
from .response_models import CatalogueResponse, JobResponse, json_response

router = APIRouter()
BASE = "/projects/{project_id}"
TASK = "image_enhancement"
INSPECTION_TASKS = {"classification", "detection", "segmentation"}
_running = {}


class EnhancementSetting(Strict):
    expectedRecipe: ResolvedEnhancementRecipe | None = None
    recipe: EnhancementRecipe | None


class EnhancementSettingResponse(Strict):
    recipe: ResolvedEnhancementRecipe | None


class EnhancementPreview(Strict):
    photoId: str
    recipe: EnhancementRecipe


class EnhancementPreviewResponse(Strict):
    sourcePhotoId: str
    originalUrl: str
    enhancedUrl: str
    derived: Literal[True] = True
    label: Literal["화질 개선 · 파생 사진"] = "화질 개선 · 파생 사진"
    recipe: ResolvedEnhancementRecipe


def engine():
    path = os.getenv("MODU_ENHANCEMENT_PYTHON", "")
    return path if path and Path(path).is_file() else None


def installed_graph():
    path = os.getenv("MODU_REALESRNET_ONNX", "")
    return Path(path) if path and Path(path).is_file() else None


def catalogue():
    models = []
    parameters = {
        "restoration": ({"epochs": [1, 50], "learningRate": [.00001, .01]}, {"epochs": 8, "learningRate": .001}),
        "denoise": ({"strength": [0, 16]}, {"strength": 4}),
        "deblur": ({"sigma": [.3, 5], "regularization": [.001, 1]}, {"sigma": 1, "regularization": .02}),
        "clahe": ({"clipLimit": [.5, 4]}, {"clipLimit": 2}),
        "flat_field": ({"referenceGrid": [1, 255]}, {}),
        "illumination": ({"gamma": [.3, 3]}, {"gamma": .7}),
        "sharpen": ({"sigma": [.3, 5], "strength": [0, 2]}, {"sigma": 1, "strength": .5}),
        "bicubic": ({"scale": [2, 4]}, {"scale": 2}),
        "lanczos": ({"scale": [2, 4]}, {"scale": 2}),
        "realesrnet": ({"scale": [4, 4]}, {"scale": 4}),
    }
    for method, name in (
        ("restoration", "사진 쌍 복원"), ("denoise", "잡음 제거"), ("deblur", "흐림 보정"),
        ("clahe", "국소 대비 보정"), ("flat_field", "평탄장 보정"), ("illumination", "조명 보정"),
        ("sharpen", "선명화"), ("bicubic", "바이큐빅 확대"), ("lanczos", "Lanczos 확대"),
        ("realesrnet", "RealESRNet 4배 확대"),
    ):
        learned = method == "realesrnet"
        trainable = method == "restoration" and bool(engine())
        ranges, defaults = parameters[method]
        models.append(dict(
            parameterScope="training" if method == "restoration" else "recipe",
            exclusiveMinimums=["strength"] if method in ("denoise", "sharpen") else [],
            parameterLengths={"referenceGrid": 9} if method == "flat_field" else {},
            model=method, displayName=name, typicalUse=name, trainable=trainable,
            engineAvailable=bool(installed_graph()) if learned else trainable if method == "restoration" else True,
            ranges=ranges, defaults=defaults,
            codeLicence=dict(status="approved", name="Apache-2.0" if method != "restoration" else "MIT",
                             source="https://github.com/kornia/kornia" if learned else
                             "https://github.com/opencv/opencv/blob/4.x/LICENSE" if method != "restoration" else None),
            weightLicence=dict(status="approved" if learned else "none",
                               name="BSD-3-Clause" if learned else None,
                               source=assets.WEIGHTS_SOURCE if learned else None),
            pretrainedAvailable=learned and bool(installed_graph()), pretrainedChoices=[learned], warmStart=False,
        ))
    return dict(task=TASK, default="restoration", models=models)


def resolve(project, recipe):
    spec = recipe.resolved()
    if recipe.method == "realesrnet":
        path = installed_graph()
        expected = os.getenv("MODU_REALESRNET_ONNX_SHA256")
        if not path or not expected or assets.sha256(path) != expected:
            raise ApiV2Error(409, "enhancement_graph_unavailable", "설치한 RealESRNet ONNX와 SHA-256을 확인하십시오.")
        spec.update(graphSha256=expected, weightSha256=assets.WEIGHTS_SHA256,
                    weightSource=assets.WEIGHTS_SOURCE, weightLicence="BSD-3-Clause")
        return spec, path
    if recipe.method == "restoration":
        # Restoration models are owned by their project. Recipes on another task use
        # same-project training results, also recorded under the regular model job ledger.
        entry = routes.require_model_kind(project, recipe.modelId, kind="restoration")
        if entry["last_state"] != "done" or entry.get("deletedAt"):
            raise ApiV2Error(409, "enhancement_graph_unavailable", "완료된 사진 쌍 복원 모델을 선택하십시오.")
        root = Path(project["models_dir"]) / recipe.modelId
        path = root / "enhancement.onnx"
        meta = read(project, recipe.modelId)
        spec["graphSha256"] = meta["enhancement"]["graphSha256"]
        return spec, path
    return spec, None


@router.get(BASE + "/enhancement/catalogue", response_model=CatalogueResponse, openapi_extra=policy("read"))
def enhancement_catalogue(project_id: str, request: Request):
    routes._project(request)
    return catalogue()


@router.get(BASE + "/enhancement/recipe", response_model=EnhancementSettingResponse, response_model_exclude_unset=True, openapi_extra=policy("read"))
def get_recipe(project_id: str, request: Request):
    project = routes._project(request)
    return dict(recipe=store.read_state(project).get("enhancementRecipe"))


@router.put(BASE + "/enhancement/recipe", response_model=EnhancementSettingResponse, response_model_exclude_unset=True, openapi_extra=policy("write", EnhancementSetting))
def set_recipe(project_id: str, request: Request, body: EnhancementSetting):
    project = routes._project(request)
    if project["task"] not in INSPECTION_TASKS:
        raise ApiV2Error(422, "unsupported_task", "분류·검출·분할 프로젝트에서 전처리를 설정하십시오.")
    with store.transaction(project) as state:
        routes._refuse_while_busy(request, project, "전처리를 바꿀")
        spec = resolve(project, body.recipe)[0] if body.recipe else None
        if spec and spec["scale"] != 1 and project["task"] != "classification":
            raise ApiV2Error(422, "enhancement_geometry", "검출과 분할의 전처리는 원본 크기를 유지해야 합니다.")
        if spec != state.get("enhancementRecipe"):
            expected = body.expectedRecipe.model_dump(exclude_none=True) if body.expectedRecipe else None
            if "expectedRecipe" in body.model_fields_set and expected != state.get("enhancementRecipe"):
                raise ApiV2Error(409, "enhancement_recipe_changed", "전처리가 바뀌었으니 현재 설정을 다시 확인하십시오.",
                                 details={"recipe": state.get("enhancementRecipe")})
            from .designation import _actor
            store.criterion_event(state, "enhancement", _actor(request))
        state["enhancementRecipe"] = spec
    return dict(recipe=spec)


def data_url(image, *, derived=False):
    preview = image.copy()
    preview.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
    if derived:
        # Keep the permanent mark outside the photographed area. Small previews
        # need room for the full label: repeat pixels without interpolating them.
        # The inspection model never receives this preview or its provenance strip.
        factor = min((288 + preview.width - 1) // preview.width, 1600 // preview.height)
        if factor > 1:
            preview = preview.resize((preview.width * factor, preview.height * factor), Image.Resampling.NEAREST)
        from backend.engine.enhancement_portable import mark_derived
        preview = mark_derived(preview)
    result = io.BytesIO()
    if derived:
        info = PngImagePlugin.PngInfo()
        info.add_text("modu.enhanced", "1")
        preview.save(result, "PNG", pnginfo=info)
        media = "image/png"
    else:
        preview.save(result, "JPEG", quality=90, subsampling=0)
        media = "image/jpeg"
    return f"data:{media};base64," + base64.b64encode(result.getvalue()).decode("ascii")


@router.post(BASE + "/enhancement/preview", response_model=EnhancementPreviewResponse, response_model_exclude_unset=True, openapi_extra=policy("compute", EnhancementPreview))
def preview_enhancement(project_id: str, request: Request, body: EnhancementPreview):
    project = routes._project(request)
    photo = routes._photo(project, store.read_state(project), body.photoId)
    spec, graph = resolve(project, body.recipe)
    try:
        with Image.open(store.photo_path(project, photo)) as im:
            value = Processor(spec, graph)(im)
    except (OSError, ValueError, RuntimeError, Image.DecompressionBombError) as exc:
        raise ApiV2Error(422, "enhancement_failed", "사진을 보정하지 못했습니다.") from exc
    return dict(sourcePhotoId=body.photoId, recipe=spec, derived=True, label="화질 개선 · 파생 사진", enhancedUrl=data_url(value, derived=True),
                originalUrl=f"/api/v2/projects/{project_id}/photos/{body.photoId}/original")


def read(project, model_id):
    path = Path(project["models_dir"]) / model_id / "model_meta.json"
    if path.is_symlink() or not path.is_file():
        raise ApiV2Error(409, "model_not_ready", "사진 쌍 복원 모델 파일을 찾을 수 없습니다.")
    from . import model_description
    return model_description.file(path, required=True)


def prediction(project, model_id, data, name):
    from backend.engine.enhancement_runtime import for_model
    root = Path(project["models_dir"]) / model_id
    meta = read(project, model_id)
    try:
        with Image.open(io.BytesIO(data)) as original:
            value = for_model(root, meta)(original)
            original_url = data_url(ImageOps.exif_transpose(original).convert("RGB"))
    except (OSError, ValueError, RuntimeError, Image.DecompressionBombError) as exc:
        raise ApiV2Error(422, "enhancement_failed", "사진 복원을 실행하지 못했습니다.") from exc
    return dict(modelId=model_id, name=name, width=value.width, height=value.height,
                derived=True, derivedLabel="화질 개선 · 파생 사진", originalUrl=original_url,
                enhancedUrl=data_url(value, derived=True),
                enhancement=meta["enhancement"], verdict="REVIEW", reason="derived_image")


def split_pairs(project, state, opts):
    import random
    groups, owners = {}, {}
    rows = []
    for i, item in enumerate(opts.pairs):
        high = routes._photo(project, state, item.highPhotoId)
        low = routes._photo(project, state, item.lowPhotoId) if item.lowPhotoId else None
        scene = item.scene.strip().casefold()
        if not scene or (low and low["sha256"] == high["sha256"]):
            raise ApiV2Error(422, "invalid_restoration_pair", "같은 장면의 서로 다른 입력과 목표 사진을 지정하십시오.")
        for photo in [high, low] if low else [high]:
            keys = [("sha256", photo["sha256"])]
            if photo.get("groupKey"):
                keys.append(("group", photo["groupKey"]))
            for key in keys:
                if owners.setdefault(key, scene) != scene:
                    raise ApiV2Error(422, "scene_conflict", "중복 사진과 부품 그룹은 같은 장면에 넣으십시오.")
        groups.setdefault(scene, []).append(i)
        group_keys = sorted({p["groupKey"] for p in [high, low] if p and p.get("groupKey")})
        rows.append(dict(groupKeys=group_keys, highPhotoId=item.highPhotoId, lowPhotoId=item.lowPhotoId, seed=opts.seed + i,
                         highName=high["name"], lowName=low["name"] if low else None,
                         highSha256=high["sha256"], lowSha256=low["sha256"] if low else None,
                         highPixels=duplicate_labels.picture(state, high),
                         lowPixels=duplicate_labels.picture(state, low) if low else None,
                         high=str(store.photo_path(project, high)), low=str(store.photo_path(project, low)) if low else None))
    keys = sorted(groups)
    if len(keys) < 6:
        raise ApiV2Error(422, "too_few_scenes", "학습·검증·시험용 서로 다른 장면이 6개 이상 필요합니다.")
    random.Random(opts.seed).shuffle(keys)
    count = max(1, round(len(keys) * .2))
    for i, key in enumerate(keys):
        for index in groups[key]:
            rows[index].update(scene=key, split="test" if i < count else "val" if i < count*2 else "train")
    return rows


def completed_epochs(project, model, entry):
    path = Path(project["models_dir"]) / model / "epoch.txt"
    try:
        return int(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return entry.get("epoch")


def recover(project, model):
    from . import training_preparation
    with store.project_lock(project):
        entry = store.job_entry(project, model)
        if (entry["last_state"] in routes.TRAINING_ACTIVE and model not in _running
                and not (entry["last_state"] == "stopping" and entry.get("cancelOwner") == training_preparation.INSTANCE)):
            with store.edit_job(project,model) as entry:
                entry.update(last_state="failed", error="학습 서버가 중단되었습니다.", finished_ns=time.time_ns())


def status(project, model):
    with store.project_lock(project):
        entry = store.job_entry(project, model)
    state = entry["last_state"]
    epoch = completed_epochs(project, model, entry)
    epochs = entry.get("epochs")
    stage = state
    if state == "running":
        stage = "finishing" if epoch is not None and epoch == epochs else "training"
    return dict(id=model, projectId=project["id"], kind="training", modelKind="restoration", device="cpu",
                state=state, stage=stage, manifestDigest=entry.get("manifestDigest"), inputReference=entry.get("inputReference"),
                epoch=epoch, epochs=epochs, error=entry.get("error"),
                **({"cancel": entry["cancel"]} if "cancel" in entry else {}),
                createdBy=entry.get("created_by"), createdAt=routes._iso(int(entry["created_at"] * 1e9)),
                startedAt=routes._iso(entry.get("started_ns")), finishedAt=routes._iso(entry.get("finished_ns")),
                elapsedSeconds=max(0, entry.get("finished_ns", time.time_ns()) - entry["started_ns"]) / 1e9
                if entry.get("started_ns") else None)


def cancel(project, model):
    from .training_preparation import stop_request
    with store.project_lock(project):
        if status(project, model)["state"] not in routes.TRAINING_ACTIVE:
            raise ApiV2Error(409, "job_finished", "이미 끝난 작업입니다.")
        _running[model].set()
        with store.edit_job(project,model) as entry:
            entry.update(stop_request())
        return status(project, model)


def train_worker(project, model, rows, opts, python, stop):
    root = Path(project["models_dir"]) / model
    ready = False
    created = False
    try:
        with store.edit_job(project,model) as entry:
            if stop.is_set():
                raise InterruptedError
            entry.update(last_state="running", started_ns=time.time_ns())
        root.mkdir()
        created = True
        settings = opts.model_dump(exclude={"pairs"})
        if opts.degradation:
            settings["degradationModel"] = DEGRADATION_VERSION
        (root / "pairs.json").write_text(
            json.dumps(dict(options=settings, pairs=rows), ensure_ascii=False), encoding="utf-8"
        )
        inputs = root / "worker-input.json"
        try:
            with TemporaryDirectory(dir=root, prefix="pair-inputs-") as work:
                snapshot = []
                for i, row in enumerate(rows):
                    if stop.is_set():
                        raise InterruptedError
                    copy = dict(row)
                    for key in ("low", "high"):
                        if row[key]:
                            staged = Path(work) / f"{i}-{key}"
                            shutil.copyfile(row[key], staged)
                            if assets.sha256(staged) != row[f"{key}Sha256"]:
                                raise ValueError("사진이 바뀌었습니다.")
                            copy[key] = str(staged)
                    snapshot.append(copy)
                inputs.write_text(json.dumps(dict(options=settings, pairs=snapshot), ensure_ascii=False),
                                  encoding="utf-8")
                with (root / "worker.log").open("w+b") as log, subprocess.Popen(
                    [python, "-m", "backend.engine.enhancement_train", str(inputs), "cpu", "--owned"],
                    cwd=Path(__file__).resolve().parents[3], env={**os.environ, "CUDA_VISIBLE_DEVICES": ""},
                    stdin=subprocess.PIPE, stdout=log, stderr=log, **session_isolation(),
                ) as proc:
                    try:
                        while proc.poll() is None:
                            if stop.wait(.2):
                                raise InterruptedError
                        if proc.returncode:
                            from backend.engine.training_exit import missing_from_log
                            if proc.returncode == 1 and (message := missing_from_log(log)):
                                raise ApiV2Error(409, "training_package_missing", message)
                            raise RuntimeError(f"enhancement worker exited {proc.returncode}")
                    finally:
                        if proc.poll() is None:
                            _terminate_owned(proc)
        finally:
            inputs.unlink(missing_ok=True)
        spec = dict(EnhancementRecipe(name="사진 쌍 복원", method="restoration", modelId=model).resolved(),
                    graphSha256=assets.sha256(root / "enhancement.onnx"))
        meta = dict(task=TASK, family=TASK, recipe="restoration", enhancement=spec, trainingOptions=settings)
        (root / "model_meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        with store.edit_job(project,model) as entry:
            if stop.is_set():
                raise InterruptedError
            entry.update(last_state="done", epoch=opts.epochs, finished_ns=time.time_ns())
        ready = True
    except Exception as exc:
        if stop.is_set():
            with store.edit_job(project, model) as entry:
                entry["epoch"] = completed_epochs(project, model, entry)
            raise InterruptedError
        logging.getLogger(__name__).exception("Restoration training failed for %s", model)
        with store.edit_job(project,model) as entry:
            entry.update(last_state="failed",
                                        epoch=completed_epochs(project, model, entry),
                                        finished_ns=time.time_ns(),
                                        error=exc.message if isinstance(exc, ApiV2Error) and exc.code == "training_package_missing"
                                        else "사진 쌍 복원 학습에 실패했습니다.")
    finally:
        if created and not ready:
            shutil.rmtree(root, ignore_errors=True)
        with store.project_lock(project):
            _running.pop(model, None)


def submit(request, project, opts):
    from . import one_press
    return one_press.project_job(
        request, project, "restoration", opts.model_dump(mode="json"),
        lambda fields: _start_restoration(request, project, opts, fields),
        lambda jid, entry: routes._job_view(request, project, jid, entry))


def _start_restoration(request, project, opts, fields):
    from .lifecycle import check_space
    python = engine()
    if not python:
        raise ApiV2Error(409, "enhancement_engine_unavailable", "화질 개선 학습 환경을 설치하십시오.")
    model = "job_enhance_" + uuid4().hex
    stop = threading.Event()
    with store.project_lock(project):
        routes._refuse_while_busy(request, project, "복원을 학습할")
        check_space(project["project_dir"])
        from backend.member_allowances import thread_slot
        from . import model_manifests, photo_pages, training_preparation
        def prepare(jid,state):
            rows = split_pairs(project,state,opts)
            photos = {pid:dict(state["photos"][pid],split=row["split"]) for row in rows
                      for pid in (row["highPhotoId"],row["lowPhotoId"]) if pid}
            digest = model_manifests.freeze(project,dict(state,photos=photos),opts.model_dump(mode="json"),
                                            edit_baseline=state["photos"])
            for row in rows:
                for key in ("low","high"):
                    if row[key]:
                        row[key] = str(model_manifests.object_path(project,row[key+"Sha256"]))
            counts = {key:sum(r["split"]==key for r in rows) for key in ("train","val","test")}
            with store.edit_job(project,jid) as entry:
                if entry["last_state"] == "stopping":
                    raise InterruptedError
                _running[jid] = stop
                entry.pop("preparing")
                entry.update(manifestDigest=digest,splitCounts=counts)
            train_worker(project,jid,rows,opts,python,stop)

        with thread_slot() as wrap, photo_pages.connection(project) as db:
            return training_preparation.dispatch(request,project,db,model,prepare,wrap=wrap,
                                                 enhancementFit=True,epochs=opts.epochs,epoch=0, **fields)


@router.post(BASE + "/enhancement/training", status_code=202, responses=json_response(JobResponse, 202),
             openapi_extra=policy("compute", RestorationTraining))
def paired_training(project_id: str, request: Request, body: RestorationTraining):
    project = routes._project(request)
    if project["task"] not in INSPECTION_TASKS | {TASK}:
        raise ApiV2Error(422, "unsupported_task", "이 과제는 쌍 복원 학습을 지원하지 않습니다.")
    return submit(request, project, body)


def results(project, model_id):
    meta = read(project, model_id)
    root = Path(project["models_dir"]) / model_id
    evaluation = root / "evaluations.json"
    rows = json.loads(evaluation.read_text(encoding="utf-8")) if evaluation.exists() else []
    held = {}
    for split in ("val", "test"):
        sample = [row for row in rows if row["split"] == split]
        if not sample:
            continue
        held[split] = dict(total=len(sample), **{
            k: {metric: sum(row[k][metric] for row in sample) / len(sample) for metric in sample[0][k]}
            for k in ("before", "after")})
    return dict(modelId=model_id, task=TASK, family=TASK, trainingOptions=meta["trainingOptions"],
                enhancement=meta["enhancement"], restorationMetrics=held, restorationPhotos=rows)


def attach_training(project, state, config):
    """Bind the selected recipe and fail before queueing unsupported engine combinations."""
    spec = state["enhancementRecipe"]
    opts = config.config_overrides or {}
    advanced = opts.get("advanced") or {}
    if opts.get("engine") != "getitune" or advanced.get("synthesis") or advanced.get("model", "").startswith(
        ("patch_", "oriented_", "rfdetr_")
    ):
        raise ApiV2Error(422, "enhancement_engine_conflict", "이 모델과 학습 옵션은 화질 개선 전처리를 지원하지 않습니다.")
    if spec["method"] == "realesrnet":
        path = installed_graph()
    elif spec["method"] == "restoration":
        model = spec["modelId"]
        entry = routes.require_model_kind(project, model, kind="restoration")
        if entry.get("deletedAt") or entry["last_state"] != "done":
            raise ApiV2Error(409, "enhancement_graph_unavailable", "완료된 사진 쌍 복원 모델을 선택하십시오.")
        root = Path(project["models_dir"]) / model
        path = root / "enhancement.onnx"
        check_held_out(project, state, spec)
    else:
        path = None
    if spec["method"] in LEARNED:
        if path is None or path.is_symlink() or not path.is_file() or assets.sha256(path) != spec["graphSha256"]:
            raise ApiV2Error(409, "enhancement_graph_unavailable", "화질 개선 ONNX 파일을 확인하십시오.")
        opts["enhancement_graph"] = str(path)
    opts["enhancement"] = spec


def check_held_out(project, state, spec):
    root = Path(project["models_dir"]) / spec["modelId"]
    rows = json.loads((root / "pairs.json").read_text(encoding="utf-8"))["pairs"]
    trained = {r[f"{side}Sha256"] for r in rows if r["split"] == "train" for side in ("high", "low")}
    trained_groups = {group for r in rows if r["split"] == "train" for group in r["groupKeys"]}
    pixels = {duplicate_labels.picture(state, dict(pixelSha256=r.get(side + "Pixels")), r[side + "Sha256"])
              for r in rows if r["split"] == "train" for side in ("high", "low")}
    pixels.update(duplicate_labels.picture(state, p) for p in state["photos"].values() if p.get("sha256") in trained)
    pixels.discard(None)
    if any(p.get("split") in ("val", "test") and
           (p["sha256"] in trained or p.get("groupKey") in trained_groups or duplicate_labels.picture(state, p) in pixels)
           for p in state["photos"].values()):
        raise ApiV2Error(422, "enhancement_split_overlap", "판정 검증·시험 사진을 복원 학습에 사용했습니다.")
