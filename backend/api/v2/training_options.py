"""Recipe capabilities shared by the advanced controls and admission checks."""

import json
import os
import subprocess
from pathlib import Path
from math import isclose, isfinite
from typing import Literal

from .paging import Limit, Offset
from .synthesis_options import Synthesis
from .training_settings import Advanced
from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field

from backend import release_gate
from backend.engine import model_files
from backend.engine.dense_backbones import BACKBONES
from backend.engine.anomalib_recipes import RECIPES as ANOMALY_RECIPES
from backend.engine.training_recipes import SOURCES
from backend.engine.finished_model import CHECK_FAILED
from backend.assistant.catalogue import policy
from backend.api.v2.errors import ApiV2Error
from . import response_models as output
from . import designation, listed_files, missed_evidence, model_description, splits, stored_results
from .model_kind import ModelKind, active_model, available_model_kinds, job_model_kind, project_model_kind

router = APIRouter()
MODELS = {
    "classification": ("efficientnet_b0", "efficientnet_b3"),
    "detection": ("yolox_tiny", "yolox_s"),
    "segmentation": ("segnext_t", "segnext_s"),
    "anomaly": ("resnet18.a1_in1k", "resnet34.a1_in1k", "wide_resnet50_2.racm_in1k", *ANOMALY_RECIPES),
}
FROZEN_MAX_TRAIN_PHOTOS = 5195  # above it 분류 경량형 is the default, when its file is there (R357)
PATCH_MODELS = tuple(BACKBONES)
PATCH_RANGES = dict(
    patchSize=[128, 256, 384],
    stride=[32, 384],
    unfreezeBlocks=[0, 2],
    patience=[1, 30],
    epochs=[1, 200],
    seed=[0, 2147483647],
    splitRatios=[0, 1],
)
SIZES = {
    "classification": [128, 224, 320],
    "detection": [320, 416, 640],
    "segmentation": [256, 512],
    "anomaly": [256, 384],
}
USES = {
    "classification": "사진 전체의 종류 분류",
    "detection": "불량 박스 위치",
    "segmentation": "불량 영역의 모양",
    "anomaly": "양품 사진과 다른 부분",
}
DISPLAY_NAMES = {
    "frozen_resnet18": "빠른 분류",
    **{key: recipe.display_name for key, recipe in ANOMALY_RECIPES.items()},
    "efficientnet_b0": "분류 경량형",
    "efficientnet_b3": "분류 정밀형",
    "rfdetr_nano_obb": "RF-DETR Nano 회전 박스 (실험용)",
    "oriented_yolox_tiny": "회전 박스 검출 (실험용)",
    "yolox_tiny": "위치 검출 경량형",
    "yolox_s": "위치 검출 표준형",
    "segnext_t": "영역 분할 경량형",
    "segnext_s": "영역 분할 표준형",
    "resnet18.a1_in1k": "정상 참조 경량형",
    "wide_resnet50_2.racm_in1k": "정상 참조 GPU 표준형",
    "resnet34.a1_in1k": "정상 참조 정밀형",
    "patch_resnet18": "원본 패치 경량형",
    "patch_resnet34": "원본 패치 표준형",
    "patch_dinov2_s": "원본 패치 DINOv2 소형",
    "patch_dinov2_b": "원본 패치 DINOv2 기본형",
}
CACHE_FILES = {
    "efficientnet_b0": "efficientnet_b0-0752-0e386130.pth",
    "yolox_tiny": "yolox_tiny_8x8.pth",
    "segnext_t": "mscan_t_20230227-119e8c9f.pth",
    "yolox_s": "yolox_s_8x8_300e_coco_20211121_095711-4592a793.pth",
    "efficientnet_b3": "efficientnet_b3_rwightman-b3899882.pth",
}

# CPU, 4 ORT threads, ten repeats of a generated 96x96 photo after a warm-up.
MEASUREMENTS = {
    model: dict(
        inputSize=size,
        msPerPhoto=ms,
        sizeBytes=nbytes,
        device="CPU",
        photoSize=[96, 96],
        warmup=1,
        repeats=10,
    )
    for model, size, ms, nbytes in (
        ("efficientnet_b0", 128, 1.91, 16879908),
        ("efficientnet_b3", 128, 4.18, 44076237),
        ("yolox_tiny", 320, 22.42, 20901838),
        ("yolox_s", 320, 25.37, 36510486),
        ("segnext_t", 256, 15.53, 18534571),
        ("segnext_s", 256, 22.70, 56945380),
        ("resnet18.a1_in1k", 256, 12.06, 11202224),
        ("resnet34.a1_in1k", 256, 25.80, 32752965),
    )
}


def bounds(task, model=None):
    result = {"splitRatios": [0, 1], "inputSize": SIZES[task], "seed": [0, 2147483647]}
    if task == "anomaly":
        if model == "wide_resnet50_2.racm_in1k":
            result["inputSize"] = [256, 384, 512]
            result["featureBudget"] = [1, 2]
        result["inputMode"] = ["auto", "whole", "tile", "combined"]
        return result
    result.update(
        epochs=[1, 200],
        patience=[1, 50],
        batchSize=[2, 32],
        learningRate=[0.000001, 0.1],
        augmentation=["none", "standard", "strong"],
    )
    if task == "detection":
        result["patience"] = result["epochs"]  # from nothing the default is the number of rounds (getitune_fit)
    if task in ("segmentation", "detection"):
        result.update(tileSize=[0, 256, 512, 640, 768, 1024], tileOverlap=[0, 384])
    result.update(classWeights=[0.01, 100.0])
    return result


def frozen_available():
    return Path(os.getenv("MODU_ANOMALY_PYTHON", "")).is_file() and available("resnet18.a1_in1k")


def catalogue_recipes(task):
    return (*MODELS[task], "oriented_yolox_tiny") if task=="detection" else MODELS[task]


def supports_warm_start(task, model):
    # Some experimental recipes also save weights, but cannot load them for another training run.
    return task != "anomaly" and model in MODELS.get(task, ())


def dense_epochs(photos, device):
    """Give small detection sets enough optimizer updates at batch four."""
    from math import ceil

    steps = max(1, ceil(photos / 4))
    budget = 700 if device.startswith("cuda") else 250
    return max(10, min(50, ceil(budget / steps)))


def _there(path):
    """An empty file is what a broken copy leaves: no start may be planned on it."""
    return path.is_file() and path.stat().st_size > 0


def available(model):
    data = Path(
        os.getenv("VISION_AI_STUDIO_USER_DATA_DIR") or Path.home() / ".modu_vision"
    )
    cache = Path(os.getenv("PRETRAINED_WEIGHTS_CACHE_DIR") or data / "getitune-weights")
    if model == "efficientnet_b3":
        cache = (
            Path(
                os.getenv("TORCH_HOME")
                or Path(os.getenv("XDG_CACHE_HOME") or Path.home() / ".cache") / "torch"
            )
            / "hub/checkpoints"
        )
    for backbone, filename, _ in BACKBONES.values():
        if model == backbone and os.getenv("MODU_ANOMALY_WEIGHTS"):
            return _there(Path(os.environ["MODU_ANOMALY_WEIGHTS"]).with_name(filename))
    if model == "wide_resnet50_2.racm_in1k":
        configured = os.getenv("MODU_ANOMALY_WEIGHTS")
        return bool(configured and _there(Path(configured).with_name("wide_resnet50_2.racm_in1k.safetensors")))
    if model in ANOMALY_RECIPES:
        configured = os.getenv("MODU_ANOMALY_WEIGHTS")
        return bool(configured and _there(Path(configured).with_name(ANOMALY_RECIPES[model].filename)))
    if model in ("yolox_tiny", "segnext_t"):
        from backend.engine.training_recipes import weight_state
        return weight_state(model, cache) == "verified"
    if model in CACHE_FILES:
        return _there(cache / CACHE_FILES[model])
    if model in MODELS["anomaly"]:
        configured = os.getenv("MODU_ANOMALY_WEIGHTS")
        if configured:
            path = Path(configured)
            return _there(path if model.startswith("resnet18") else path.with_name("resnet34.a1.safetensors"))
    return False


def starts_from_file(model):
    """Whether a training of this model starts from its own pretrained file. The file has to be there: the setting of
    the server can only switch the files of these models off (0), and no training fetches one."""
    return available(model) and (model not in CACHE_FILES or os.getenv("MODU_GETITUNE_PRETRAINED") != "0")


def default_network():
    """The EfficientNet model of a training that names none, the one button among them. No choice of the server starts
    from nothing while a model with its file can be trained (R357), so 정밀형 is taken where only its file is there (R384)."""
    models = MODELS["classification"]
    return next((model for model in models if starts_from_file(model)), models[0])


@router.get("/projects/{project_id}/training/catalogue", responses=output.json_response(output.CatalogueResponse),
            openapi_extra=policy("read"))
def training_catalogue(project_id: str, request: Request, speed: Literal["fast", "precise"] = "fast"):
    from . import store
    from .routes import TrainingBody, _project, _training_preview, _training_request

    project = _project(request)
    task = project["task"]
    if task == "image_enhancement":
        from .enhancement import catalogue
        return catalogue()
    if task == "text_reading":
        from .ocr_family import catalogue
        return catalogue()
    state = store.read_state(project)
    try:
        _, defaults, _, _ = _training_preview(request, project, TrainingBody(speed=speed), preview_split=False)
    except ApiV2Error as exc:
        if exc.code not in ("engine_unavailable", "anomaly_engine_unavailable", "patch_engine_unavailable"):
            raise
        defaults = {}
    anomaly = task == "anomaly"
    python = os.getenv("MODU_ANOMALY_PYTHON" if anomaly else "MODU_GETITUNE_PYTHON")
    engine_available = bool(python and Path(python).is_file())

    entries = []
    for model in catalogue_recipes(task):
        typical_use = USES[task]
        weight_source = ANOMALY_RECIPES[model].weight_source if model in ANOMALY_RECIPES else SOURCES.get(model)
        if model.startswith(("anomalib_dinomaly", "anomalib_anomalydino_")):
            weight_source = "https://github.com/facebookresearch/dinov2/blob/main/MODEL_CARD.md"
        if model.startswith("anomalib_anomalydino_"):
            typical_use = "양품의 전경 패치와 비교해 다른 부분을 표시합니다."
        elif model.startswith("anomalib_dinomaly"):
            typical_use = "양품 특징의 복원 오차로 이상 위치를 표시합니다."
        entries.append(
            dict(
                model=model,
                typicalUse=typical_use,
                engineAvailable=engine_available,
                trainable=engine_available and (not anomaly or available(model)),
                ranges=bounds(task, model),
                codeLicence=dict(
                    status="approved",
                    name="Apache-2.0",
                    source=(
                        "https://github.com/open-edge-platform/anomalib"
                        if anomaly
                        else "https://github.com/open-edge-platform/geti"
                    ),
                ),
                weightLicence=dict(
                    status="approved" if anomaly else "unresolved",
                    name="Apache-2.0" if anomaly else None,
                    source=weight_source,
                ),
                pretrainedAvailable=available(model),
                pretrainedChoices=(
                    [True]
                    if anomaly
                    else [False, True]
                    if starts_from_file(model)
                    else [False]
                ),
                warmStart=supports_warm_start(task, model),
                augmentationLevels=None
                if anomaly
                else dict(
                    none="크기 맞춤·정규화",
                    standard="방향 보존, 밝기·대비 ±10% (확률 0.5)",
                    strong="방향 보존, 밝기·대비 ±25% (확률 0.5)",
                ),
                measurement=MEASUREMENTS.get(model),
            )
        )
    if task == "detection":
        oriented = entries[-1]
        for option in ("tileSize", "tileOverlap"):
            oriented["ranges"].pop(option)
        oriented.update(typicalUse="길쭉한 부품의 축 정렬", weightLicence=dict(status="unused",name=None,source=None))
        interpreter, weights = rfdetr_installation()
        entries.append(dict(model="rfdetr_nano_obb", typicalUse="실제 사진의 회전 박스 후보 검토",
                            engineAvailable=interpreter, trainable=interpreter and weights,
                            pretrainedAvailable=weights, pretrainedChoices=[True], warmStart=False,
                            augmentationLevels=None, ranges=rfdetr_ranges(), measurement=None,
                            codeLicence=dict(status="approved", name="MIT / Apache-2.0",
                                             source="https://pypi.org/project/libreyolo/1.8.0/"),
                            weightLicence=dict(status="approved", name="CC BY 4.0",
                                               source="https://huggingface.co/LibreYOLO/LibreRFDETRn-obb")))
    if not anomaly:
        patch_input = {
            "classification": "양품과 불량 이름표로 학습합니다. 사진에 불량 위치를 표시할 필요는 없습니다.",
            "detection": "확인한 박스로 불량 위치를 학습합니다.",
            "segmentation": "사진에 칠하고 확인한 불량 영역으로 학습합니다.",
        }[task]
        for model in PATCH_MODELS:
            backbone = BACKBONES[model][0]
            installed = Path(os.getenv("MODU_ANOMALY_PYTHON","")).is_file()
            entries.append(dict(model=model,typicalUse=f"실험용. {patch_input} 원본 해상도에서 불량 위치 후보를 표시합니다. 실제 사진 시험에서는 기본 모델보다 낫다는 근거를 얻지 못했습니다.",engineAvailable=installed,
                                trainable=installed and available(backbone),ranges=PATCH_RANGES,
                                pretrainedChoices=[True],pretrainedAvailable=available(backbone),warmStart=False,
                                augmentationLevels=None,measurement=None,
                                codeLicence=dict(status="approved",name="Apache-2.0",source="https://github.com/huggingface/pytorch-image-models/blob/main/LICENSE"),
                                weightLicence=dict(status="approved",name="Apache-2.0",source="https://huggingface.co/timm/"+backbone)))
    # Of a classification the default can be another model, so each of these shows the settings of its own training.
    own = {}
    train_count = 0
    custom = splits.chosen(task, state)
    if task == "classification" and defaults.get("engine") == "getitune":
        from . import scratch_recipe
        train_count = scratch_recipe.training_photos(state)
        for model in MODELS[task]:
            try:
                own[model] = _training_request(
                    request, {**project, "source_dataset_dir": str(store.photos_dir(project))}, speed, model=model,
                    input_state=state, advanced=Advanced(model=model)).config_overrides
            except ApiV2Error:  # 빠른 분류 has an engine of its own, and it can be the only one
                break
    elif task in ("detection", "segmentation"):
        from . import detection

        # Both snapshot writers assign the reviewed photos in place. Keep the catalogue read-only.
        checked = [(pid, p.copy()) for pid, p in state["photos"].items() if p.get("reviewed")]
        detection.assign_state(state, checked, masks=task == "segmentation")
        train_count = sum(p["split"] == "train" for _, p in checked)
    has_inspection_training = any(j["kind"] == "training" and job_model_kind(j) == "inspection"
                                  for j in state["jobs"].values())
    for entry in entries:
        model = entry["model"]
        entry["displayName"] = DISPLAY_NAMES[model]
        values = dict.fromkeys(entry["ranges"])
        if model in PATCH_MODELS:
            values.update(patchSize=256, stride=128, unfreezeBlocks=0, patience=6, epochs=36, seed=42)
            if not custom and not has_inspection_training:
                count = sum(bool(p.get("label") or p.get("reviewed")) for p in state["photos"].values())
                values["splitRatios"] = [.7, .15, .15] if count >= 30 else [.75, .25, 0]
        elif model == "rfdetr_nano_obb":
            values.update(epochs=8, batchSize=4, inputSize=384)
        elif anomaly:
            values.update(inputSize=256, seed=42)
        else:
            mine = own.get(model, {} if defaults.get("frozen_backbone") else defaults)
            values.update(
                epochs=mine.get("epochs"), batchSize=mine.get("batch_size"),
                inputSize=None if task == "segmentation" else mine.get(
                    "input_size", 224 if task == "classification" else None
                ),
                augmentation="standard", seed=472,
                patience=5 if task == "classification" else 10 if task == "detection" else None,
                learningRate={"yolox_s": .001, "yolox_tiny": .001, "oriented_yolox_tiny": .0002, "efficientnet_b3": .01,
                              "segnext_t": .001, "segnext_s": .001}.get(model, .0049),
            )
            if train_count and values["batchSize"]:
                # getitune_fit.fit caps a batch at the number of training photos.
                values["batchSize"] = min(train_count, values["batchSize"])
        if custom:
            values["splitRatios"] = custom["ratios"]
        elif task == "classification" and model not in PATCH_MODELS:
            total = sum(bool(p.get("label")) for p in state["photos"].values())
            values["splitRatios"] = list(splits.default_ratios(total))
        values["pretrained"] = model == "rfdetr_nano_obb" or anomaly or model in PATCH_MODELS or starts_from_file(model)
        values["warmStart"] = None
        if task == "detection" and "patience" in values and model not in PATCH_MODELS:
            # getitune_fit.default_patience: a detector from nothing runs all its rounds, one from weights waits 10.
            entry["patienceWithWeights"] = values["patience"]
            if not values["pretrained"]:
                values["patience"] = values["epochs"]
        if model in PATCH_MODELS or task == "segmentation":
            entry["synthesis"] = Synthesis.model_json_schema()
        entry["defaults"] = values
    default = default_network() if task == "classification" else MODELS[task][0]
    if anomaly:
        wide = "wide_resnet50_2.racm_in1k"
        device = defaults.get("getitune_device", "cpu")
        if device.startswith("cuda") and available(wide):
            try:
                free = subprocess.check_output([python, "-I", "-c",
                    "import sys, torch; print(torch.cuda.mem_get_info(int(sys.argv[1]))[0])",
                    device.partition(":")[2] or "0"], timeout=15)
                if int(free) >= 6 * 1024**3:
                    default = wide
            except (OSError, ValueError, subprocess.SubprocessError):
                pass
        entries[0]["typicalUse"] = ("양품 사진과 다른 부분을 찾습니다. 서버의 GPU 메모리가 6GiB 이상이면 "
                                    "더 큰 특징 추출 모델을 사용합니다.")
    search_refusal = None
    if task == "classification":
        from . import automatic_training, scratch_recipe
        scratch = scratch_recipe.choice(request, project, state)
        for entry in entries:
            if entry["model"] in scratch_recipe.MODELS and scratch:
                entry["fromNothing"] = scratch
        installed = frozen_available()
        if defaults.get("frozen_backbone"):
            default = "frozen_resnet18"
        elif not installed:
            taken = next(entry for entry in entries if entry["model"] == default)
            taken["typicalUse"] += " · 이 서버에는 빠른 분류가 설치되지 않아 이 모델을 기본으로 사용합니다."
        entries.append(dict(model="frozen_resnet18", displayName=DISPLAY_NAMES["frozen_resnet18"],
                            typicalUse=("이름표가 2개 이상일 때 기본으로 사용합니다. "
                                        "미리 학습한 특징은 그대로 두고 이름표를 구분하는 마지막 단계만 학습합니다. "
                                        f"학습 사진이 {FROZEN_MAX_TRAIN_PHOTOS:,}장보다 많고 서버에 분류 경량형의 사전 학습 파일이 있으면 "
                                        "분류 경량형을 기본으로 사용합니다. "
                                        "양품 이름표가 있으면 불량 종류의 수와 관계없이 학습하면서 합격 기준을 정합니다. "
                                        "이어 학습은 지원하지 않습니다. 결과와 재검 사진에 모델이 본 곳을 표시합니다."),
                            engineAvailable=Path(os.getenv("MODU_ANOMALY_PYTHON", "")).is_file(),
                            trainable=installed, ranges=dict(splitRatios=[0, 1]),
                            defaults=dict(splitRatios=entries[0]["defaults"]["splitRatios"]), pretrainedAvailable=available("resnet18.a1_in1k"),
                            pretrainedChoices=[True], warmStart=False, augmentationLevels=None, measurement=None,
                            codeLicence=dict(status="approved", name="Apache-2.0 / BSD-3-Clause",
                                             source="https://github.com/scikit-learn/scikit-learn/blob/main/COPYING"),
                            weightLicence=dict(status="approved", name="Apache-2.0", source=SOURCES["resnet18.a1_in1k"])))
        from . import pass_line
        for entry in entries:
            entry["passLineNotice"] = pass_line.before_training(state, entry["model"])
        _, search_refusal = automatic_training.picked(request, project, state, search_choices(project, state), 2)
    return dict(task=task, default=default, models=entries, searchRefusal=search_refusal)


def invalid(message):
    raise ApiV2Error(422, "invalid_training_option", message)


def require_synthesis_fit(advanced, dimensions):
    """Reject only impossible crops, before reserving a worker. A tile must lie within a photo."""
    if not advanced or not advanced.synthesis:
        return
    from backend.engine.synthetic_defects import tile_roi

    policy = advanced.synthesis.model_dump()
    minimum = policy["size"][0]
    tile = (advanced.patchSize or 256) if advanced.model in PATCH_MODELS else advanced.tileSize
    if tile and tile < minimum:
        invalid(f"타일 한 변이 {tile}픽셀이어서 최소 {minimum}픽셀인 합성 불량을 넣을 수 없습니다. "
                "타일을 키우거나 합성할 불량의 최소 크기를 줄이십시오.")
    best = None
    for w, h in dimensions:
        if type(w) is not int or type(h) is not int or min(w, h) <= 0:
            return  # Unknown legacy dimensions cannot prove that no crop fits.
        l, t, r, b = tile_roi(policy, (w, h), (0, 0, w, h))
        available = max(0, min(r - l, b - t))
        if available >= minimum:
            return
        best = max(best or 0, available)
    if best is not None:
        invalid(f"관심 영역의 짧은 변이 최대 {best}픽셀이어서 최소 {minimum}픽셀인 합성 불량을 넣을 수 없습니다. "
                "관심 영역을 넓히거나 합성할 불량의 최소 크기를 줄이십시오.")


def require_synthesis_catalogue(db, advanced):
    if advanced and advanced.synthesis:
        require_synthesis_fit(advanced, db.execute(
            "SELECT json_extract(body,'$.width'),json_extract(body,'$.height') FROM photos"))


def require_class_weights(task, counts, advanced):
    """Match the names used in the frozen training inputs, before queuing a job."""
    if not advanced or advanced.classWeights is None:
        return
    if task == "classification":
        totals = counts["labels"]
    elif task == "detection":
        totals = counts["reviewedBoxesPerClass"]
    elif task == "segmentation":
        totals = counts["photosPerClass"]
    else:
        return
    names = {name for name, n in totals.items() if n}
    if task == "segmentation":
        names.add("background")
        if advanced.synthesis and advanced.synthesis.targetClass:
            names.add(advanced.synthesis.targetClass)
    if set(advanced.classWeights) != names:
        invalid("가중치를 설정한 종류와 학습에 사용할 종류가 다릅니다. 사진과 이름표를 확인하고 고급 학습을 다시 여십시오.")


def rfdetr_installation():
    return tuple(Path(os.getenv(key, "")).is_file() for key in
                 ("MODU_RFDETR_OBB_PYTHON", "MODU_RFDETR_OBB_WEIGHTS"))


def rfdetr_ranges():
    return dict(inputSize=[384], epochs=[1, 200], batchSize=[2, 32], splitRatios=[0, 1])


def keeps_default(task, advanced):
    """Whether this request trains exactly what a start without options trains: it names no option, or only the shares
    of the split. Shares place photos; they never choose the kind of model. The seed of a classification split goes
    with its shares; in the other tasks a seed also starts the training itself and stays an option of its own."""
    given = set(advanced.model_dump(exclude_none=True))
    if not given:
        return task == "detection"  # an empty set in a detection search is the one-button setting (dense_auto)
    return "splitRatios" in given and given <= ({"splitRatios", "seed"} if task == "classification" else {"splitRatios"})


def trains_plainly(task, advanced, defaults):
    """Whether the request adds nothing to ``defaults``, the engine settings of the default training. A seed given with
    the shares still starts a fine-tuned classifier; the frozen one has nothing to start."""
    return keeps_default(task, advanced) and (advanced.seed is None or bool(defaults.get("frozen_backbone")))


def requested_model(task, advanced):
    """The ``model`` of ``routes._training_request``: None asks for the default kind, "recipe" for the first recipe of
    the task, which is what every other option without a named model trains."""
    if advanced is None or keeps_default(task, advanced):
        return None
    return advanced.model or "recipe"


def _validate_model_name(task, model):
    if model in catalogue_recipes(task) or (task != "anomaly" and model in PATCH_MODELS):
        return
    if (task, model) in (("classification", "frozen_resnet18"), ("detection", "rfdetr_nano_obb")):
        return
    invalid("이 작업에서 지원하지 않는 모델입니다.")


def resolve(task, options, defaults, device, *, enforce_memory=True):
    values = options.model_dump(exclude_none=True)
    model = values.pop("model", None) or (default_network() if task == "classification" else MODELS[task][0])
    _validate_model_name(task, model)
    if model == "frozen_resnet18" and task == "classification":
        # The shares place photos and leave this classifier as it is; the seed belongs to them.
        if (set(values) - {"pretrained", "splitRatios", "seed"} or values.get("pretrained") is False
                or ("seed" in values and "splitRatios" not in values) or not frozen_available()):
            invalid("빠른 분류는 서버 가중치가 필요하며 분할 비율 외의 학습 설정을 지원하지 않습니다.")
        for key, (low, high) in dict(splitRatios=[0, 1], seed=[0, 2147483647]).items():
            given = values.get(key, low)
            if any(not low <= item <= high for item in (given if isinstance(given, list) else [given])):
                invalid(f"{key}: 허용 범위 {low}–{high}")
        return dict(values, model=model, pretrained=True)
    if model == "oriented_yolox_tiny" and values.get("warmStart"):
        invalid("회전 모델은 처음부터 학습합니다.")
    native_obb = model == "rfdetr_nano_obb" and task == "detection"
    if native_obb and not all(rfdetr_installation()):
        invalid("서버에 RF-DETR 회전 엔진과 사전학습 파일이 필요합니다.")
    patch = model in PATCH_MODELS and task != "anomaly"
    ranges = rfdetr_ranges() if native_obb else PATCH_RANGES if patch else bounds(task, model)
    if "tileOverlap" in values and values["tileOverlap"] >= values.get("tileSize", 0):
        invalid("겹침 폭은 지정한 타일보다 작아야 합니다.")
    if model == "oriented_yolox_tiny" and values.get("tileSize"):
        invalid("회전 모델은 전체 사진으로 학습합니다.")
    for key, value in values.items():
        if key == "synthesis" and (patch or task == "segmentation"):
            if value.get("pasteFraction") and task != "segmentation":
                invalid("붙여넣기에는 분할 마스크가 필요합니다.")
            if values.get("warmStart") or values.get("unfreezeBlocks"):
                invalid("합성 실험은 독립된 학습으로 시작하십시오.")
            if not patch and values.get("tileSize",values.get("inputSize",256)) != values.get("inputSize",256):
                invalid("원본 픽셀 학습의 타일과 입력 크기가 같아야 합니다.")
            continue
        if key == "splitRatios":
            if (
                len(value) != 3
                or min(value[:2]) <= 0
                or value[2] < 0
                or not isclose(sum(value), 1)
            ):
                invalid(
                    "학습·검증 비율은 양수이고 시험 비율은 0 이상이며 합계는 1이어야 합니다."
                )
        elif native_obb and key == "pretrained":
            if not value:
                invalid("RF-DETR 회전 모델은 사전학습 가중치가 필요합니다.")
        elif native_obb and key not in ranges:
            invalid(f"{key}: 이 모델에서 지원하지 않습니다.")
        elif key == "pretrained" and patch and value:
            continue
        elif key == "pretrained" and not patch:
            if (
                task == "anomaly"
                and not value
                or task != "anomaly"
                and value
                and not starts_from_file(model)
            ):
                invalid(
                    "이 모델의 서버 설정에서 요청한 사전학습 방식을 사용할 수 없습니다."
                )
        elif key == "warmStart" and task != "anomaly" and not patch:
            continue
        elif key not in ranges:
            invalid(f"{key}: 이 모델에서 지원하지 않습니다.")
        elif key in ("inputSize", "tileSize", "patchSize", "augmentation", "inputMode", "featureBudget"):
            if value not in ranges[key]:
                invalid(f"{key}: 허용값 {ranges[key]}")
        else:
            low, high = ranges[key]
            items = value.values() if key == "classWeights" else [value]
            if not items or any(not low <= item <= high for item in items):
                invalid(f"{key}: 허용 범위 {low}–{high}")
    result = {"model": model, **values}
    if native_obb:
        return {"inputSize": 384, "epochs": 8, "batchSize": 4, **result, "pretrained": True}
    if patch:
        result.setdefault("patchSize",256)
        result.setdefault("stride",result["patchSize"]//2)
        result.setdefault("epochs",36)
        if result["stride"] > result["patchSize"]:
            invalid("이동 간격은 패치 크기 이하여야 합니다.")
        if not available(BACKBONES[model][0]):
            invalid("서버에 백본 가중치가 없습니다.")
        return dict(result,pretrained=True)
    if task == "anomaly" and not available(model):
        invalid("서버에 이 백본의 사전학습 파일이 없습니다.")
    if task != "anomaly":
        result.setdefault("pretrained", starts_from_file(model))
        if "warmStart" in result:
            if values.get("pretrained"):
                invalid("이전 모델 가중치와 외부 사전학습 가중치 중 하나만 선택하십시오.")
            result["pretrained"] = False
        result.setdefault("augmentation", "standard")
        if enforce_memory and device.startswith("cuda"):
            check_memory(task, *memory_inputs(task, result, defaults), device, model)
    return result


def require_weights(task, options):
    """``pretrained=true`` for a model whose file is not there: the start refuses it as the look before the start does,
    before a job exists and before a search pays for an earlier candidate."""
    if task in MODELS and options and options.pretrained:
        resolve(task, Advanced(model=options.model, pretrained=True), {}, "cpu", enforce_memory=False)


def memory_inputs(task, options, defaults):
    return (
        options.get("batchSize", defaults["batch_size"]),
        options.get("inputSize", defaults.get("input_size", 224 if task == "classification" else max(SIZES[task]))),
    )


def memory_estimate(task, batch, size, device, model=None):
    from backend.engine.dense_auto import memory_limit, training_memory_bytes
    from .training_device import free_bytes

    variable = {"frozen_resnet18": "MODU_ANOMALY_PYTHON",
                "rfdetr_nano_obb": "MODU_RFDETR_OBB_PYTHON"}.get(model, "MODU_GETITUNE_PYTHON")
    try:
        free = free_bytes(variable, int(device.partition(":")[2] or 0))
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        raise ApiV2Error(
            503, "memory_unknown", "GPU 가용 메모리를 확인할 수 없습니다."
        ) from exc
    estimate = training_memory_bytes(model, batch, size, task)
    limit = memory_limit(free)
    return dict(estimatedBytes=estimate, availableBytes=free, limitBytes=limit, fits=estimate <= limit)


def detection_memory_fits(model, size, device, batch=4):
    """Whether one-button detection training at this input fits; False when the free memory is unknown."""
    try:
        return memory_estimate("detection", batch, size, device, model)["fits"]
    except ApiV2Error as exc:
        if exc.code != "memory_unknown":
            raise
        return False


def check_memory(task, batch, size, device, model=None):
    memory = memory_estimate(task, batch, size, device, model)
    if not memory["fits"]:
        invalid(f"GPU 메모리 여유가 부족합니다. 예상 사용량 {memory['estimatedBytes']:,} B, "
                f"가용 메모리 {memory['availableBytes']:,} B, 한도(가용 메모리의 80%) {memory['limitBytes']:,} B입니다. "
                "한 번에 보는 사진 수나 입력 크기를 줄이십시오.")


def split_digest(state):
    import hashlib
    from .missed_evidence import flag

    rows = [
        (
            pid,
            p.get("split"),
            p.get("sha256"),
            p.get("revision"),
            p.get("label"),
            p.get("groupKey"),
        )
        for pid, p in sorted(state["photos"].items())
        # Kept in the input record for evaluations, never part of the split a model was trained on.
        if not flag(p, "carried")
    ]
    return hashlib.sha256(json.dumps(rows).encode()).hexdigest()


class Comparison(BaseModel):
    model_config = ConfigDict(extra="forbid")
    models: list[str] = Field(min_length=2, max_length=5)


@router.put(
    "/projects/{project_id}/models/{model_id}/active", response_model=output.ActivatedModel,
    openapi_extra=policy("write", designation.Designation)
)
def activate_model(project_id: str, model_id: str, request: Request, body: designation.Designation | None = None):
    """Designate the operating model (운영 모델) with a record; see designation.designate."""
    from . import routes

    return designation.designate(request, routes._project(request), model_id, body)


def comparison_cohort(state, split=None):
    """Select from the immutable training input without running an evaluation."""
    photos = state["photos"]
    selected = split or ("test" if any(p.get("split") == "test" for p in photos.values()) else "val")
    return selected, {pid: p for pid, p in photos.items() if p.get("split") == selected}


def compare(request, project, models, split=None, policy_snapshot=None):
    from . import evaluation_orientation, inspection_region, model_binding, model_manifests, routes, store, verdict

    if len(models) != len(set(models)):
        invalid("비교할 모델을 서로 다르게 선택하십시오.")
    snapshots, metrics, digests, inputs, scored = [], [], [], [], []
    at_saved_criterion = split is None and project["task"] == "classification"
    regional = project["task"] in inspection_region.SUPPORTED
    settings = policy_snapshot
    if settings is None or regional and inspection_region.KEY not in settings:
        live = inspection_region.live(project)
        if live is None:
            raise ApiV2Error(503, "settings_unreadable",
                             "프로젝트 설정을 읽지 못해 모델을 비교하지 않았습니다. 잠시 후 다시 비교하십시오.")
        settings = live if settings is None else dict(settings, **{inspection_region.KEY: live.get(inspection_region.KEY)})
    override = settings.get("review_threshold")
    # Read once: every model is scored under the same region, also when it changes during the comparison.
    region = settings.get(inspection_region.KEY) if regional else None
    for model in models:
        routes._model(request, project, model)
        job = store.job_entry(project, model)
        digest = job.get("manifestDigest")
        if not digest:
            raise ApiV2Error(409, "different_split", "학습 입력 기록이 없어 비교할 수 없습니다.",
                             details={"comparability": "not_comparable", "legacyModel": True})
        state = model_manifests.model_state(project, model)
        selected, cohort = comparison_cohort(state, split)
        normal = verdict.project_normal_classes(store.all_labels(state), state) \
            if project["task"] == "classification" else set()
        snapshots.append((selected, cohort, normal))
        digests.append(digest)
        inputs.append((model, job, digest, state))
    first_split, first, first_normal = snapshots[0]
    keys = {(pid, p["sha256"]) for pid, p in first.items()}
    if any(s != first_split or {(pid, p["sha256"]) for pid, p in cohort.items()} != keys
           for s, cohort, _ in snapshots[1:]):
        raise ApiV2Error(409, "different_split", "평가 사진 구성이 달라 비교할 수 없습니다.",
                         details={"comparability": "not_comparable"})
    # Every model has answered whether it can be compared. No score is stored before that, nor before the last is there.
    for (model, job, digest, state), (selected, cohort, normal) in zip(inputs, snapshots):
        # "-timed": scores kept before per-photo times carried their device and photo size are scored again.
        # "-calls": scores kept before each photo's call (verdict before the hold, score, boxes) was recorded.
        cache_key = ("selection" if split == "val" else selected) + "-timed-calls"
        if split is None and project["task"] in ("classification", "anomaly"):
            # Older comparisons omit the classifier's pre-threshold misses and raw anomaly distances.
            cache_key += "-photo-evidence"
        if project["task"] == "detection":
            state["review_threshold"] = override
            cache_key += "-detector-cutoff-v4"
        # v3: a classifier without a pass line misses the defects that it called good. Until 2026-12-29 none of its answers
        # was a pass, so that its kept scores name no missed defect at all beside models whose misses are counted.
        cache_key += "-scored-v3" if project["task"] == "classification" else "-scored-v2"
        if project["task"] == "classification":
            # The cohort has the labels of training. A comparison is valid only
            # for those roles and the current designation of the good class.
            roles = dict(trained=sorted(normal), current=sorted(verdict.project_normal_classes(
                store.all_labels(state), dict(settings, photos={}))), revision=settings.get("normalRevision"),
                label=settings.get("normal_label"), required=settings.get("normalLabelRequired"),
                manifest=digest)
            cache_key += "-roles-v6-" + model_manifests.digest_bytes(model_manifests.encoded(roles))
        if at_saved_criterion:
            # Keep the recorded photos and label roles, and replay the current criterion.
            # A user comparison is distinct from the more conservative selection ranking.
            calibration = (settings.get("calibrations") or {}).get(model) or {}
            criterion = dict(review_threshold=override, missRateTarget=settings.get("missRateTarget", .05),
                             calibrations={model: {k: calibration.get(k) for k in ("passCutoff", "rejectCutoff")}})
            state.update(criterion)
            cache_key += "-saved-criterion"
        if regional:
            state[inspection_region.KEY] = region
        if region:
            # Scores belong to the pixels the model saw and to what may pass under them.
            cache_key += "-region-" + inspection_region.digest_of(region)
        # Scores belong to the model files that gave them. Where these cannot be named the key does not say so.
        before = model_files.digests(model_binding.folder(project, model)) if project.get("models_dir") else None
        files = model_files.digest_of(before or {})
        if files:
            cache_key += "-files-" + files
        if project.get("models_dir") and (Path(project["models_dir"]) / model / "patch.onnx").is_file():
            # Older patch comparisons only kept the highest local score.
            cache_key += "-patch-photo"
        if not evaluation_orientation.stands(project, model, job):
            # Kept scores may repeat an evaluation that read turned photos as stored.
            cache_key += "-upright"
        kept = job.get("comparisonScores", {})
        cached = stored_results.comparison(stored_results.row(project, model, job), cache_key)
        if project.get("models_dir") and not files:
            cached = None
        if at_saved_criterion and cached and cached.get("classificationCriterion") != criterion:
            cached = None
        if project["task"] == "detection" and cached and cached.get("reviewThresholdOverride") != override:
            cached = None
        if cached is None:
            cached = _score(request, project, [model], selected, state, ranking_candidates=split == "val",
                            comparison=True)
            if project["task"] == "detection":
                cached["reviewThresholdOverride"] = override
            if at_saved_criterion:
                cached["classificationCriterion"] = criterion
            now = files and model_binding.after_measuring(project, model, before)
            if files and not now:
                raise model_files.changed_during_evaluation()
            # Not kept when the score had to make the stored evaluation first: the key names the files without it.
            if isinstance(kept, dict) and (files or not project.get("models_dir")) and now == files:
                scored.append((model, cache_key, cached))
        if at_saved_criterion:
            cached = _classification_comparison_facts(project, model, state, cohort, normal, cached)
        metrics.append(cached)
    for model, cache_key, cached in scored:
        with store.edit_job(project, model) as entry:
            entry.setdefault("comparisonScores", {})[cache_key] = cached
    normal = first_normal
    # The same label can mean a pass for one model and a reject (or a category) for another.
    def answer(photo, good):
        label_good = photo.get("label") in good if good else None
        return [(part, label_good) for part in model_manifests.truth(photo)]

    changes = [pid for pid in first if any(answer(cohort[pid], good) != answer(first[pid], normal)
                                           for _, cohort, good in snapshots[1:])]
    # Photos are served from the first model's pinned evidence, so a photo removed since training still opens.
    # A project record without an id (an internal caller) gets the photos without addresses.
    evidence = f"/api/v2/projects/{project['id']}/models/{models[0]}/evidence/photos" if project.get("id") else None
    photos = [dict(compared_photo(project["task"], pid, first[pid], normal),
                   thumbnailUrl=evidence and f"{evidence}/{pid}/thumbnail",
                   previewUrl=evidence and f"{evidence}/{pid}/preview")
              for pid in sorted(first)]
    return {**{k: v for k, v in metrics[0].items() if k not in ("reviewThresholdOverride", "classificationCriterion")},
            # The search ranks its candidates by what is counted here of the validation photos (``search_jobs.rank``).
            "models": [compared_work(r["models"][0]) if split is None else dict(r["models"][0], **review_parts(r["models"][0]))
                       for r in metrics],
            "regionRevision": inspection_region.revision(settings) if region else None,
            "photos": photos,
            "comparability": "same_manifest" if len(set(digests)) == 1 else "same_photos",
            "manifestDigests": digests, "differentLabelPhotos": len(changes),
            "differentLabels": sum(len(set.union(*(set(answer(cohort[pid], good)) for _, cohort, good in snapshots))
                                        - set.intersection(*(set(answer(cohort[pid], good)) for _, cohort, good in snapshots))) for pid in changes),
            "rankingAllowed": not changes and not any(r["models"][0].get("failed") for r in metrics),
            "canReevaluate": first_split == "test"}


def compared_work(score):
    """A model of a comparison with the work of people as its result page tells it. While this release opens no automatic pass
    the photos that the model would pass go to a person: they are in ``review`` and ``heldPasses``, and their calls say
    REVIEW. Which candidate is better is told by ``modelReview``, else ``recordedReview``, else ``review``, as
    ``model_use.retested`` reads them. The kept scores are not changed, so that older ones are told by the same rule."""
    from . import release_answers, review_counts
    if release_answers.closed() and score.get("photos"):
        score = dict(review_counts.held_scores(score), photos=[
            dict(call, verdict="REVIEW") if call.get("verdict") == "OK" else call for call in score["photos"]])
    return dict(score, **review_parts(score))


def review_parts(score):
    """The two reasons why a person sees a photo of this comparison, as the list of models counts them: the model was not
    sure (``modelReview``), or it called the photo good and the pass is held (``heldPasses``). Read from the recorded
    calls. Nothing as long as the parts do not add up to ``review``."""
    calls = [c for c in score.get("photos") or [] if isinstance(c, dict) and c.get("verdict") == "REVIEW"]
    held = sum(c.get("modelVerdict") == "OK" or bool(c.get("missed")) for c in calls)
    unsure = sum(c.get("modelVerdict") == "REVIEW" and not c.get("missed") for c in calls)
    if not score.get("photos") or score.get("failed") or held + unsure != score.get("review"):
        return {}
    return dict(modelReview=unsure, heldPasses=held)


def compared_photo(task, photo_id, photo, normal):
    """A compared photo and its answer from the first model's recorded labels."""
    if task == "detection":
        truth, defective = sorted({b["cls"] for b in photo.get("boxes") or []}), bool(photo.get("boxes"))
    elif task == "segmentation":
        truth, defective = list(photo.get("maskClasses") or []), bool(photo.get("defectPixels"))
    elif task == "anomaly":
        truth, defective = [photo.get("label")] if photo.get("label") else [], photo.get("label") not in (None, "good")
    else:
        label = photo.get("label")
        truth = [label] if label else []
        defective = None if not normal or label is None else label not in normal
    if photo.get("recordedMiss"):
        defective = True
    return dict(id=photo_id, name=photo.get("file") or photo.get("name") or photo_id, defective=defective, truth=truth,
                width=photo.get("width"), height=photo.get("height"))


def model_verdict(result):
    """The verdict at the threshold before the automatic-pass hold turned a pass into review."""
    raw = result.get("verdictAtThreshold")
    if raw in ("OK", "NG", "REVIEW"):
        return raw
    if result.get("heldModelGood") or result.get("reason") == "unverified_empty_detection":
        return "OK"
    return result.get("verdict")


def pass_candidate(result, task, normal_classes):
    """A defect classified as good still counts as missed when confidence or policy triggers review."""
    return (result.get("verdict") == "OK" or model_verdict(result) == "OK"
            or (task == "classification" and result.get("prediction") in normal_classes))


def answer_of(result, task, normal_classes):
    """What the model itself says about a photo, before any hold: "OK", "REVIEW" or "NG"."""
    if pass_candidate(result, task, normal_classes):
        return "OK"
    # A weak answer goes to a person, but the label it names is what the model learned.
    return "NG" if task == "classification" else model_verdict(result) or "REVIEW"


def answer_counts(defects, goods):
    """The counts that tell whether a candidate learned anything (``search_jobs.learned_nothing``)."""
    from backend.engine.training_rounds import answered

    row = answered(defects, goods)
    return dict(defects=row["defects"], goods=row["goods"], rejectedGoods=row["rejected"])


def photo_call(photo_id, result, raw, *, missed=None, anomaly=False, patch=False):
    """One model's call on one compared photo, for the side-by-side view (scores 0..1)."""
    boxes = result.get("boxes")
    regions = result.get("regions")
    marks = boxes if isinstance(boxes, list) else regions if isinstance(regions, list) else None
    scores = [m.get("confidence") for m in marks or [] if isinstance(m.get("confidence"), (int, float))]
    score = result.get("confidence")
    if not isinstance(score, (int, float)):
        score = max(scores, default=0.0) if marks is not None else None
    elif score > 1:
        score = score / 100
    distance = result.get("score") if anomaly else None
    if not isinstance(distance, (int, float)) or not isfinite(distance):
        distance = None
    shown = None
    if marks is not None:
        shown = [dict(x=float(m["x"]), y=float(m["y"]), w=float(m["w"]), h=float(m["h"]),
                      cls=None if patch else m.get("cls"),
                      confidence=m.get("confidence"))
                 for m in sorted(marks, key=lambda m: -(m.get("confidence") or 0))[:20]
                 if all(isinstance(m.get(k), (int, float)) for k in ("x", "y", "w", "h"))]
    verdict = result.get("verdict")
    return dict(photoId=photo_id, verdict=verdict if verdict in ("OK", "NG", "REVIEW") else None,
                modelVerdict=raw if raw in ("OK", "NG", "REVIEW") else None,
                score=None if anomaly or score is None else float(score),
                missed=missed, anomalyScore=distance,
                **(dict(patchScore=result["score"], patchThreshold=result["threshold"]) if patch else {}),
                prediction=result.get("prediction"), boxes=shown,
                regions=len(regions) if isinstance(regions, list) else None)


def _scorable(task, result, *, patch=False):
    """Do not confuse an inference error (also routed to review) with a scored photo."""
    def finite(value):
        return type(value) in (float, int) and isfinite(value)

    if (not isinstance(result, dict) or result.get("processingError") or result.get("truncated")
            or result.get("reason") in ("processing_failed", "model_evidence_unavailable", "model_not_ready", "box_limit")):
        return False
    if patch and not (finite(result.get("score")) and 0 <= result["score"] <= 1
                      and finite(result.get("threshold"))):
        return False
    if task == "classification":
        return (isinstance(result.get("prediction"), str) and bool(result["prediction"])
                and finite(result.get("confidence")) and 0 <= result["confidence"] <= 1)
    if result.get("verdict") not in ("OK", "NG", "REVIEW"):
        return False
    if task == "anomaly":
        return finite(result.get("score"))
    if task in ("detection", "segmentation"):
        marks = result.get("boxes" if task == "detection" else "regions")
        return isinstance(marks, list) and all(
            isinstance(mark, dict) and finite(mark.get("confidence")) for mark in marks)
    return True


def _model_good_classes(runtime, evaluation, state):
    """The spelling predicted by a model can predate a rename of the good label."""
    from backend.api.routes_evaluation import _evaluation_class_semantics
    from . import store, verdict

    metadata = getattr(runtime, "metadata", None) or {"classes": (evaluation.get("confusion") or {}).get("labels", [])}
    names = store.normal_names(state)
    classes = metadata.get("classes") or [*store.all_labels(state), *(names or [])]
    roles = _evaluation_class_semantics(metadata, "classification")["roles"]
    return verdict.project_normal_classes(classes, state, roles)


def _good_role(project, runtime, evaluation, state):
    """The classes that count as good, whether the model has one good class, and whether it is the one of its own record: what
    the doors ask before a pass."""
    from . import verdict
    if project["task"] != "classification":
        return set(), True, True
    normal = _model_good_classes(runtime, evaluation, state)
    record = getattr(runtime, "metadata", None) or getattr(runtime, "meta", None) or {}
    if record.get("normalClasses"):   # a patch model names its good class so, and has no pass line
        record = dict(passGate=dict(normalClass=record["normalClasses"][0]))
    return normal, verdict.one_good_class(state, normal), verdict.own_good_class(state, normal, record)


def _classification_comparison_facts(project, model, state, cohort, normal, recorded):
    """Annotate complete saved calls, including old comparisons, without rescoring or modifying the cache."""
    if not normal or not cohort or len(recorded.get("models", [])) != 1:
        return recorded
    score = recorded["models"][0]
    calls = score.get("photos") or []
    if (score.get("failed") or score.get("modelId") != model or score.get("total") != len(cohort)
            or len(calls) != len(cohort)
            or any(not isinstance(c, dict) or not isinstance(c.get("photoId"), str)
                   or not isinstance(c.get("prediction"), str) or not c["prediction"] for c in calls)
            or {c["photoId"] for c in calls} != set(cohort)
            or any(not photo.get("label") for photo in cohort.values())):
        return recorded
    # The model can still use the former spelling of the good label. Use the same roles as _score.
    from backend.engine.getitune_runtime import classifier
    try:
        runtime = classifier(model, Path(project["models_dir"])) if project.get("models_dir") else None
        evaluation = stored_results.row(project, model, state["jobs"][model]).get("evaluation") or {}
        predicted_good = _model_good_classes(runtime, evaluation, state)
    except (OSError, ValueError):
        return recorded
    if not predicted_good:
        return recorded
    defective = {pid for pid, photo in cohort.items() if photo["label"] not in normal or photo.get("recordedMiss")}
    annotated = [dict(call, misclassifiedDefect=call["photoId"] in defective and call["prediction"] in predicted_good)
                 for call in calls]
    errors = sum(call["misclassifiedDefect"] for call in annotated)
    if (type(score.get("missed")) is not int or not 0 <= score["missed"] <= errors
            or type(score.get("wrong")) is not int or not errors <= score["wrong"] <= len(cohort)
            or any(type(c.get("missed")) is not bool or (c["missed"] and not c["misclassifiedDefect"])
                   for c in annotated)
            or sum(c["missed"] for c in annotated) != score["missed"]):
        return recorded
    return dict(recorded, models=[dict(score, photos=annotated, defects=len(defective), misclassifiedDefects=errors)])


def classification_comparison(state):
    """Score and reopen category errors using the same frozen names and explicit renames."""
    from . import label_names, store, verdict
    normal = verdict.project_normal_classes(store.all_labels(state), state)
    others = label_names.apart(state)
    earlier = {label: {label_names.meaning(name, others) for name in names} for label, names in label_names.history(state)[0].items()}
    good_names = {label_names.meaning(name, others) for name in (store.normal_names(state) or [])}

    def misclassified(truth, prediction):
        # Treat only an explicit rename as the same class, never two unrelated good-sounding names.
        actual, said = label_names.meaning(truth, others), label_names.meaning(prediction, others)
        return actual != said and said not in earlier.get(truth, ()) and not (
            truth in normal and actual in good_names and said in good_names)

    return normal, misclassified


def with_answers(task, photos, calls, normal):
    """The calls of an evaluation made again with what each photo is: ``defective`` True or False, None where it is not known."""
    def answer(photo):
        if photo.get("recordedMiss"):
            return True
        if task == "detection":
            return bool(photo.get("boxes"))
        if task == "segmentation":
            return bool(photo.get("defectPixels"))
        label = photo.get("label")
        if label is None or task == "classification" and not normal:
            return None
        return label != "good" if task == "anomaly" else label not in normal
    return [dict(call, defective=answer(photos[call["photoId"]])) for call in calls]


def _retest_cutoff(runtime, normal, own, policy, limits):
    """A hold at 1 is not a measured pass line. Without its own line count every defect called good."""
    gate = (getattr(runtime, "metadata", None) or {}).get("passGate") or {}
    if (limits is None or not own or gate.get("normalClass") not in normal
            or gate.get("cutoff") is None or policy.get("effectiveThreshold") is None):
        return False
    limits.update(passThreshold=policy["effectiveThreshold"], failThreshold=policy.get("effectiveDefectThreshold"))
    return True


def _ordinary(runtime, limits, at_cutoff, ranking):
    """Whether a good answer is taken at the ordinary decision, because the classifier has no pass line or none in force."""
    gate = (getattr(runtime, "metadata", None) or {}).get("passGate")
    return not ranking and gate is not None and (gate.get("cutoff") is None or limits is not None and not at_cutoff)


def _score(request, project, models, split, state, ranking_candidates=False, *, comparison=False, bound=None, limits=None):
    """``bound``: the one classifier of ``models``, opened from files whose identity the caller records."""
    import time
    from . import evaluation_orientation, inspection_region, model_binding, model_manifests, model_timing, routes, store, verdict
    from .missed_evidence import flag
    from backend.engine.getitune_runtime import classifier
    from backend.engine.getitune_detection import Detector

    digest = split_digest(state)
    split = split or (
        "test"
        if any(p.get("split") == "test" for p in state["photos"].values())
        else "val"
    )
    from hashlib import sha256

    ids = sorted(pid for pid, p in state["photos"].items() if p.get("split") == split)
    photos = [state["photos"][pid] for pid in ids]
    photo_digest = sha256(json.dumps(ids, separators=(",", ":")).encode()).hexdigest()
    if not photos:
        invalid("비교할 보류 사진이 없습니다.")
    normal, misclassified = classification_comparison(state)
    if comparison:
        # Asked in one place for stored answers and for answers of now, or the same two models would be counted by two rules.
        state = store.copied(state, **{verdict.OF_TRAINING: True})

    entries, proven = [], False
    for model in models:
        model_description.require(project, model)
        root = Path(project["models_dir"]) / model
        task = project["task"]
        if (ranking_candidates and (root / "validation-only.json").is_file()
                and inspection_region.same_as_training(project, model, state)):
            entries.append(validation_metrics(project, model, root, state))
            continue
        entry = stored_results.row(project, model, state["jobs"].get(model, {}))
        evaluation = entry.get("evaluation") or {}
        if (task == "classification" and evaluation.get("split") == split and not entry.get("enhancement")
                and inspection_region.same_as_training(project, model, state)
                and evaluation_orientation.stands(project, model, entry)
                # Not one that is known to have measured other files than the model has now.
                and (model_binding.evaluation_files(project, model, entry).same is not False if bound is None else
                     model_binding.evaluation_files(project, model, entry, bound.files.digests)[:2] == (True, "evaluation"))):
            predictions = {r["photoId"]: r for r in evaluation.get("predictionRows", [])
                           if _scorable(task, r)}
            if predictions.keys() >= set(ids) and not (root / "patch.onnx").exists():
                runtime = classifier(model, root.parent)
                policy_normal, one, own = _good_role(project, runtime, evaluation, state)
                stored_results.require(project, model, "validation_scores.json")
                policy = routes._validation_policy(runtime, state) or {}
                threshold = store.review_threshold(state)
                at_cutoff = _retest_cutoff(runtime, policy_normal, own, policy, limits)
                # Without a line in force a good answer is taken at the ordinary decision (``verdict.called_good_counts``).
                loose = _ordinary(runtime, limits, at_cutoff, ranking_candidates)
                missed = rejected = review = wrong = flagged_good = unsure = 0
                calls, answers = [], ([], [])
                for pid in ids:
                    truth = state["photos"][pid]["label"]
                    pred = predictions[pid]["prediction"]
                    cutoff = policy.get("effectiveThreshold" if pred in policy_normal else "effectiveDefectThreshold",threshold)
                    decision = raw = verdict.verdict(pred,predictions[pid]["confidence"],policy_normal,cutoff)
                    if not one:
                        decision = raw = "REVIEW"
                    elif decision == "OK" and (policy.get("reviewAllNormal") or not own or inspection_region.hidden(state)
                                               # An evaluation made again counts the work of today, as ``routes._predict``.
                                               or limits is not None and not release_gate.automatic_pass()):
                        decision = "REVIEW"
                    if loose and one and pred in policy_normal:
                        raw = verdict.verdict(pred, predictions[pid]["confidence"], policy_normal, threshold)
                    # Ranking and safety checks still count every defect classified as good.
                    recorded = bool(state["photos"][pid].get("recordedMiss"))
                    miss = (recorded or truth not in normal) and (raw == "OK" if (comparison and not loose or at_cutoff) and not ranking_candidates
                                                                  else pred in policy_normal)
                    unsure += raw == "REVIEW" and not miss
                    calls.append(photo_call(pid, dict(prediction=pred, confidence=predictions[pid]["confidence"],
                                                      verdict=decision), raw, missed=miss if normal and one else None))
                    missed += miss
                    answers[truth in normal and not recorded].append("OK" if pred in policy_normal else "NG")
                    # A held pass is not a false alarm of the model. Keep the operational
                    # verdict on the photo for the workload forecast.
                    flagged_good += not recorded and truth in normal and (raw if limits is not None else decision) != "OK"
                    rejected += not recorded and truth in normal and decision == "NG"
                    review += decision == "REVIEW"
                    wrong += miss or misclassified(truth, pred)
                if limits is not None:
                    calls = with_answers(task, state["photos"], calls, normal)
                entries.append(dict(modelId=model,total=len(ids),photoIdsHash=photo_digest,photos=calls,
                                    missed=missed if normal and one else None,falseRejects=rejected if normal else None,
                                    **({} if own else {"foreignGood": True}),
                                    **({} if limits is None else {"modelReview": unsure}),
                                    flaggedGood=flagged_good,review=review,wrong=wrong,msPerPhoto=None,
                                    **(answer_counts(*answers) if normal else {}),
                                    sizeBytes=sum(p.stat().st_size for p in root.glob("*.onnx"))))
                continue
        if task in ("segmentation", "anomaly"):
            with model_manifests.refusing():
                finish_evidence(project, root, task)
        from backend.engine.patch_runtime import load
        runtime = load(root)
        patch = (root / "patch.onnx").is_file()
        if runtime is None and task == "classification":
            runtime = bound or classifier(model, root.parent)
        policy_normal, one, own = _good_role(project, runtime, evaluation, state)
        if runtime is None and task == "detection":
            runtime = Detector(project, model)
        if runtime is None and task == "segmentation":
            # One session for the whole comparison, as an inspection run opens it (not one per photo).
            from backend.engine.segmentation_runtime import Segmenter
            runtime = Segmenter(root)
        if not proven:
            model_manifests.prove_originals(project, photos)
            proven = True
        at_cutoff = loose = False
        if limits is not None and task == "classification" and not patch:
            at_cutoff = _retest_cutoff(runtime, policy_normal, own, routes._validation_policy(runtime, state) or {}, limits)
        if task == "classification" and not patch:
            loose = _ordinary(runtime, limits, at_cutoff, ranking_candidates)
        oriented_rows = []
        location_hits = 0
        missed = rejected = review = wrong = flagged_good = unsure = 0
        durations, sizes, calls, answers = [], [], [], ([], [])
        failed = limited = unreadable = 0
        for photo, pid in zip(photos, ids):
            if flag(photo, "unreadable"):
                # The picture of a recorded miss is gone. It cannot be shown to pass inspection now, so it is a miss.
                unreadable += 1
                missed += 1
                wrong += 1
                calls.append(photo_call(pid, {}, None, missed=True))
                continue
            try:
                data = model_manifests.object_path(project, photo["sha256"]).read_bytes()
                begin = time.perf_counter()
                result = routes._predict(request, project, model, data, photo["name"],
                                         policy_state=state, runtime=runtime)
            except (ApiV2Error, OSError, ValueError, RuntimeError) as exc:
                if isinstance(exc, ApiV2Error) and exc.code not in ("unreadable", "engine_error"):
                    raise
                result = None
            if not _scorable(task, result, patch=patch):
                # An overflowing detector ran to the box limit. Retain only its timing for
                # comparison. It remains a failed prediction in every safety calculation.
                if (comparison and task == "detection" and isinstance(result, dict)
                        and result.get("truncated") is True and result.get("reason") == "box_limit"
                        and result.get("verdict") == "REVIEW" and result.get("boxes")
                        and _scorable(task, dict(result, truncated=False, reason=None))):
                    limited += 1
                    durations.append(time.perf_counter() - begin)
                    sizes.append(model_timing.photo_size(data))
                failed += 1
                review += 1
                calls.append(photo_call(pid, dict(verdict="REVIEW"), None))
                continue
            if limits is not None and task != "classification" and not limits:
                if task == "anomaly":
                    limits.update(passThreshold=result.get("passThreshold", result.get("threshold")),
                                  failThreshold=result.get("failThreshold", result.get("threshold")))
                elif result.get("threshold") is not None:
                    limits.update(passThreshold=result["threshold"])
            durations.append(time.perf_counter() - begin)
            sizes.append(model_timing.photo_size(data))
            if result.get("alignment") is not None:
                classes = runtime.meta["classes"]
                truth = [dict(rotated=b["rotated"],category_id=classes.index(b["cls"])+1)
                         for b in photo["boxes"] if b.get("rotated") and b["cls"] in classes]
                oriented_rows.append((truth,result["boxes"]))
            if task == "detection" and ranking_candidates:
                from .automatic_training import box_hits
                location_hits += box_hits(result["boxes"], photo["boxes"], result.get("threshold", store.review_threshold(state)))
            decision = result["verdict"]
            defect = (
                bool(photo.get("boxes"))
                if task == "detection"
                else bool(photo.get("defectPixels"))
                if task == "segmentation"
                else photo["label"] != "good"
                if task == "anomaly"
                else photo["label"] not in normal
            ) or bool(photo.get("recordedMiss"))
            raw = model_verdict(result)
            if loose and one and result["prediction"] in policy_normal:
                raw = verdict.verdict(result["prediction"], result["confidence"], policy_normal, store.review_threshold(state))
            # Keep the per-photo flags and model totals tied to the same recorded decision.
            miss = defect and (raw == "OK" if task == "classification" and (comparison and not loose or at_cutoff) and not ranking_candidates
                               else pass_candidate(result, task, policy_normal))
            unsure += raw == "REVIEW" and not miss
            calls.append(photo_call(pid, result, raw, anomaly=task == "anomaly", patch=patch,
                                    missed=miss if task != "classification" or normal and one else None))
            missed += miss
            answers[not defect].append(answer_of(result, task, policy_normal))
            flagged_good += not defect and (raw if limits is not None else decision) != "OK"
            rejected += not defect and decision == "NG"
            review += decision == "REVIEW"
            wrong += task == "classification" and (miss or misclassified(photo["label"], result["prediction"]))
        if limits is not None:
            calls = with_answers(task, state["photos"], calls, normal)
        extra = dict(unreadableMisses=unreadable) if unreadable else {}
        if failed:
            if comparison and failed != limited:
                invalid("판정하지 못한 사진이 있어 모델을 비교할 수 없습니다. 원본 사진과 모델 상태를 확인한 뒤 다시 시도하십시오.")
            extra["failed"] = failed
        if task == "detection" and ranking_candidates and not failed:
            from .localization_gate import detection_counts, sufficient_localization
            extra["locationHits"] = location_hits
            if isinstance(runtime, Detector):
                # The search still compares candidates: it must not open the test photos.
                evaluation = runtime.evaluate_split("val", state.get("review_threshold"))
                extra["sufficientLocalization"] = sufficient_localization(detection_counts(evaluation))
        if oriented_rows and not failed:
            from backend.engine.oriented_metrics import summarize
            extra["orientedMetrics"] = summarize(oriented_rows,runtime.meta["classes"])
            extra["orientedMetrics"]["candidateFloor"] = "inspection_policy"
        inspection = task != "classification" or bool(normal)
        if inspection and not failed:
            extra.update(answer_counts(*answers))
        if not own:
            extra["foreignGood"] = True
        if limits is not None and not failed:
            extra["modelReview"] = unsure   # photos the model itself was not sure of, before any hold
        has_good = task != "detection" or any(not p.get("boxes") for p in photos)
        # The first photo also opens the runtime; it is timed but not counted when there are others.
        warm = 1 if len(durations) > 1 else 0
        timing = model_timing.record_comparison(project, model, durations[warm:], sizes[warm:], warm) if durations else None
        entries.append(
            dict(
                **extra,flaggedGood=flagged_good if not failed else None,modelId=model,
                total=len(photos),photos=calls,
                photoIdsHash=photo_digest,
                missed=missed if inspection and one and not failed else None,
                falseRejects=rejected if inspection and not failed and has_good else None,
                review=review,
                wrong=wrong if task == "classification" and not failed else None,
                msPerPhoto=timing["medianMs"] if timing else None,
                timing=timing,
                sizeBytes=sum(p.stat().st_size for p in root.glob("*.onnx")),
            )
        )
    return dict(
        split=split,
        splitDigest=digest,
        photoIdsHash=photo_digest,
        usedForSelection=split == "val",
        usedForPassPolicy=project["task"] in ("segmentation", "anomaly"),
        total=len(photos),
        models=entries,
    )


@router.post(
    "/projects/{project_id}/models/compare", responses={**output.json_response(output.ComparisonResponse), **output.json_response(output.EvaluationPending,202)},
    openapi_extra=policy("compute", Comparison)
)
def compare_models(project_id: str, request: Request, body: Comparison):
    from . import routes, store

    project = routes._project(request)
    from . import evaluation_jobs
    if project["task"] == "image_enhancement":
        invalid("복원 모델은 각 모델의 검증·시험 지표에서 확인하십시오.")
    fn = compare
    if project["task"] == "text_reading":
        from .ocr_learning import compare as fn
    return evaluation_jobs.comparison(request, project, "compare", body.models,
        lambda receipt: evaluation_jobs.run(project,"comparison",fn,request,project,body.models,receipt=receipt),
        now=lambda: evaluation_jobs.asked_now(project), models=body.models)


class Search(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    maxRuns: int = Field(ge=2, le=4)
    candidates: list[Advanced] | None = Field(default=None, min_length=2, max_length=4)
    # What the person confirmed after the pre-start check named it, as for a single training.
    confirmations: list[Literal["pretrained_required"]] = []


def search_choices(project, state):
    """Every candidate the server can choose for a search, in the order it takes them. A model without its file is none
    of them beside one that starts from its file."""
    task = project["task"]
    models = list(MODELS[task])
    if task in ("anomaly", "classification"):
        models = [m for m in models if starts_from_file(m)] or (models if task == "classification" else [])
    if task == "detection":
        labels = [b for p in state["photos"].values() if p.get("reviewed") for b in p.get("boxes", [])]
        if labels and all(b.get("rotated") for b in labels):
            models.append("oriented_yolox_tiny")
    return [Advanced(model=m, inputSize=s) for s in SIZES[task] for m in models]


def _server_choice(request, project, budget):
    from . import automatic_training, store

    state = store.read_state(project)
    chosen, refused = automatic_training.picked(request, project, state, search_choices(project, state), budget)
    if refused:
        invalid(refused)
    return automatic_training.kept(project["task"], chosen)


@router.post(
    "/projects/{project_id}/training/search", status_code=202, responses=output.json_response(output.JobResponse, 202),
    openapi_extra=policy("compute", Search)
)
async def search_models(project_id: str, request: Request, body: Search):
    """Train within the requested run budget and rank only on validation photos."""
    from . import routes, search_jobs, store

    project = routes._project(request)
    task = project["task"]
    if task in ("text_reading", "image_enhancement"):
        invalid("이 과제는 후보 탐색을 지원하지 않습니다.")
    candidates = body.candidates or await run_in_threadpool(_server_choice, request, project, body.maxRuns)
    if len(candidates) < 2:
        invalid("서버에 비교할 수 있는 후보가 두 개 이상 필요합니다.")
    if any(
        c.splitRatios != candidates[0].splitRatios
        or (c.splitRatios and c.seed != candidates[0].seed)
        for c in candidates
    ):
        invalid("탐색 후보는 같은 분할 비율과 분할 시드를 사용해야 합니다.")
    if len(candidates) > body.maxRuns:
        invalid("후보 수가 실행 예산을 초과합니다.")

    # An omitted model deliberately uses the default. A blank or unknown name is a broken choice:
    # refuse the entire plan before allocating a job or running a valid earlier candidate.
    for candidate in candidates:
        if candidate.model is not None:
            _validate_model_name(task, candidate.model)
    from .training_history import visible_job
    response = await run_in_threadpool(
        lambda: search_jobs.submit(request, project, candidates, body.maxRuns, confirmations=body.confirmations))
    return visible_job(response, getattr(request.state, "team_actor", None))


def apply_split(project, state, ratios, seed):
    """The person's own shares, stratified over whole picture and part groups before any crops or tiles exist."""
    photos = state["photos"]
    kept = splits.record(state)
    assigned = splits.assign(project["task"], photos, kept, ratios=ratios, seed=seed, state=state)
    shares = dict(zip(splits.SPLITS, ratios))
    if any(len({assigned[pid] for pid in ids if pid in assigned}) > 1 for ids in splits.part_groups(photos, state)) or any(
            not shares[split] for split in assigned.values()):
        invalid("기존 학습에 사용한 사진 그룹의 분할과 충돌합니다.")
    if not all(
        split in assigned.values()
        for split, r in zip(("train", "val", "test"), ratios)
        if r
    ):
        invalid("요청한 분할에 필요한 독립 사진 그룹이 부족합니다.")
    for pid, split in assigned.items():
        photos[pid]["split"] = split
    return assigned


def validation_metrics(project, model, root, state):
    """What ``_score`` counts for one candidate, from the rows kept when it was trained. The model does not run again and
    the test photos stay unopened until a candidate is chosen."""
    from hashlib import sha256

    from . import anomaly, inspection_region, model_manifests, store
    from backend.engine.segmentation_runtime import assessment

    rows = stored_results.file(project, model, "validation-only.json")
    region, task = state.get(inspection_region.KEY), project["task"]
    if project["task"] == "anomaly":
        cfg = stored_results.described(project, model, "patchcore-input.json")
        facts = anomaly.assessment(rows, state, model, cfg.get("targetReviewShare"),
                                   require_release=cfg.get("anomalyPolicyVersion") == 3, field_gate=True)
    else:
        facts = assessment(rows, store.review_threshold(state))

    def answer(row):
        """The stored score as the product answers it (``routes._predict``), or None when the photo has no answer."""
        if task != "anomaly":
            return dict(verdict=row["verdict"], verdictAtThreshold=row["verdictAtThreshold"], threshold=facts["threshold"],
                        width=row.get("width"), height=row.get("height"),
                        regions=[*(row.get("foundRegions") or []), *row["falseRegions"]])
        if not anomaly.valid_score(row["score"]):
            return None
        verdict = anomaly.decision(row["score"], facts)
        result = dict(verdict=verdict, heldModelGood=verdict == "REVIEW" and anomaly.decision(
            row["score"], dict(facts, reason=None)) == "OK")
        try:
            if region:
                import numpy as np
                scores = np.load(root / f"{row['photoId']}.scores.npy", allow_pickle=False)
                result.update(width=scores.shape[1], height=scores.shape[0],
                              regions=inspection_region.geometry.anomaly_regions(scores, facts["threshold"]))
            data = model_manifests.object_path(project, state["photos"][row["photoId"]]["sha256"]).read_bytes()
        except (OSError, ValueError):
            return None
        if anomaly.capture_fault(row["score"], facts, inspection_region.prepare(project, data, state)[0]):
            result.update(verdict="REVIEW", heldModelGood=False)
        return result

    failed = missed = rejected = review = flagged_good = 0
    answers = ([], [])
    for row in rows:
        result = answer(row)
        if result is None:
            failed += 1
            review += 1
            continue
        result = inspection_region.finish(result, region)
        defect = row["label"] == "defect" if task == "anomaly" else row["defective"]
        defect = defect or bool((state["photos"].get(row["photoId"]) or {}).get("recordedMiss"))
        missed += defect and pass_candidate(result, task, ())
        answers[not defect].append(answer_of(result, task, ()))
        flagged_good += not defect and result["verdict"] != "OK"
        rejected += not defect and result["verdict"] == "NG"
        review += result["verdict"] == "REVIEW"
    ids = sorted(r["photoId"] for r in rows)
    return dict(
        modelId=model,
        total=len(rows),
        photoIdsHash=sha256(json.dumps(ids, separators=(",", ":")).encode()).hexdigest(),
        flaggedGood=None if failed else flagged_good,
        **({"locationHits": sum(values["found"] for r in rows for values in r.get("perClass", {}).values())} if task == "segmentation" else {}),
        **({"failed": failed} if failed else answer_counts(*answers)),
        missed=None if failed else missed,
        falseRejects=None if failed else rejected,
        review=review,
        wrong=None,
        msPerPhoto=None,
        sizeBytes=sum(p.stat().st_size for p in root.glob("*.onnx")),
    )


from threading import Lock

_evidence_lock = Lock()


def finish_evidence(project, root, task, *, designating=False):
    """Make the stored evaluation of a model that has none yet, one that won a search.

    Never for a model whose identity is recorded: the evaluation is one of the files of that identity, so a model
    without it is not the one that was designated. The reader is told so. ``designating``: a manager designates the
    model, and the identity is taken after this."""
    from . import evaluation_jobs, model_binding

    name = f"{task}-results.json"
    if not root or (root / name).is_file():
        return
    unfinished = (root / "validation-only.json").is_file()
    if not designating:
        model_binding.require_evidence(project, root.name, name, unfinished)
    if unfinished:
        evaluation_jobs.evaluated(project, root.name, name, lambda: (root / name).is_file() or None,
                                  lambda: _make_evidence(project, root, task, name, designating))


def _make_evidence(project, root, task, name, designating):
    from threading import Event
    from . import model_binding, store

    with _evidence_lock:
        if (root / name).is_file():
            return
        if not designating:   # designated meanwhile
            model_binding.require_evidence(project, root.name, name, True)
        if task == "segmentation":
            from backend.engine.segmentation_runtime import evaluate

            from backend.engine import training_files

            recipe = json.loads(
                (root / "getitune-input.json").read_text(encoding="utf-8")
            )
            evaluate(root, training_files.recipe(project["project_dir"], recipe, ("val", "test")), Event())
        else:
            from backend.engine.getitune_adapter import anomaly_evidence

            source = Path(
                json.loads((root / "test-source.json").read_text(encoding="utf-8"))
            )
            if not source.resolve().is_relative_to(store.v2_dir(project).resolve()):
                invalid("프로젝트 분할 경로가 다릅니다.")
            rows = json.loads((source / "photos.json").read_text(encoding="utf-8"))
            anomaly_evidence(root, source, rows, Event())


def configure(request, project, source, state, advanced, config, validation_only):
    from . import routes

    if advanced.warmStart:
        routes._model(request, project, advanced.warmStart, kind="inspection")
        contract = model_description.contract(project, advanced.warmStart)
    defaults = config.config_overrides or {}
    if defaults.get("engine") not in ("getitune", "anomalib"):
        invalid("제품 엔진에서만 고급 학습을 사용할 수 있습니다.")
    if trains_plainly(project["task"], advanced, defaults):
        # Shares alone, or the one-button setting of a detection search (dense_auto): the default training as it is.
        defaults.update(validation_only=validation_only, advanced={})
        return
    resolved = resolve(project["task"], advanced, defaults, defaults["getitune_device"], enforce_memory=False)
    if project["task"] == "classification":
        names = sorted(
            {p["label"] for p in state["photos"].values() if p["label"]},
            key=lambda n: (
                n.lower() not in ("ok", "good", "normal", "pass", "정상_ok", "정상"),
                n.lower(),
            ),
        )
    elif project["task"] == "detection":
        names = [
            r["name"]
            for r in json.loads(
                (source / "annotations_train.json").read_text(encoding="utf-8")
            )["categories"]
        ]
    elif project["task"] == "segmentation":
        from .segmentation import samples as read_input

        samples = read_input(source)
        names = samples["classes"]
    if advanced.model in PATCH_MODELS and project["task"]=="classification":
        if advanced.synthesis and len(names)==1 and names == defaults.get("normal_classes"):
            defect_name = advanced.synthesis.targetClass or "결함"
            if defect_name in names:
                invalid("양품과 합성 불량의 이름이 같습니다.")
            names.append(defect_name)
        if len(names)!=2 or len(defaults.get("normal_classes",[]))!=1:
            invalid("양품 이름표 하나와 불량 이름표 하나가 필요합니다.")
    if advanced.synthesis and project["task"] == "segmentation" and advanced.model not in PATCH_MODELS:
        if advanced.synthesis.targetClass not in names[1:]:
            invalid("합성 불량에 대응하는 프로젝트 이름표를 선택하십시오.")
    if advanced.classWeights is not None and set(advanced.classWeights) != set(names):
        invalid("가중치 이름은 모든 학습 클래스와 일치해야 합니다.")
    if advanced.warmStart:
        if validation_only and state["jobs"].get(advanced.warmStart, {}).get(
            "splitDigest"
        ) != split_digest(state):
            invalid(
                "탐색에서 이전 가중치는 동일한 분할로 학습한 모델만 사용할 수 있습니다."
            )
        tile = resolved.get("tileSize")
        size = defaults.get("input_size", 224)
        if project["task"] == "segmentation":
            from backend.engine.segmentation_geometry import measure

            geometry = measure(samples["rows"])
            size = geometry["input_size"]
            tile = resolved.get("tileSize", geometry["tileSize"])
        overlap = resolved.get("tileOverlap")
        if project["task"] == "detection" and tile and overlap is None:
            overlap = tile // 4
        if (
            contract.get("tileOverlap") != overlap
            or contract["classes"] != names
            or contract["model"] != resolved["model"]
            or contract["inputSize"] != resolved.get("inputSize", size)
            or contract["tileSize"] != tile
        ):
            invalid("이전 모델의 클래스 순서, 레시피 또는 입력 계약이 다릅니다.")
    defaults["validation_only"] = validation_only
    defaults["advanced"] = resolved
    if "pretrained_weights" in defaults and not resolved["pretrained"] and (
        advanced.pretrained is False or advanced.warmStart or resolved["model"] not in ("yolox_tiny", "segnext_t")
    ):
        defaults["pretrained_weights"] = dict(used=False, reason="disabled")


def recorded_strength(entry, search, model):
    """Automatic searches keep the requested budget on the parent, not on the trained child."""
    if search and search.get("automatic"):
        if search.get("singleReason"):
            return None
        return {1: "fast", 2: "normal", 4: "precise"}.get(search.get("maxRuns"))
    if search is not None or entry.get("searchId"):
        return None  # A candidate's own speed describes its recipe, not a chosen strength.
    return entry.get("speed")


def recorded_options(meta):
    """Attach the model's class order to positional weights without changing the saved options."""
    options = meta.get("trainingOptions") or meta.get("advanced") or None
    if not isinstance(options, dict) or not isinstance(options.get("classWeights"), list):
        return options
    names = meta.get("classes")
    if (isinstance(names, list) and names and len(names) == len(options["classWeights"])
            and all(isinstance(name, str) and name.strip() for name in names)
            and len(set(names)) == len(names)):
        return {**options, "classWeightNames": names}
    return options


def recorded_test_photo_uses(entry):
    """Report separate uses without turning a cached comparison into a stored evaluation."""
    uses = []
    scores = entry.get("comparisonScores")
    if isinstance(scores, dict) and any(
        isinstance(result, dict) and result.get("split") == "test" for result in scores.values()
    ):
        uses.append("comparison")
    if entry.get("testPhotosUsedForEnhancement") is True:
        uses.append("enhancement")
    return uses


def listed_metrics(request, project, folder, entry, facts_state, *, meta, searched):
    """One record for each split, the recorded mode and the evidence used by the model list. The designation
    asks for a reason for every miss in them (``designation.known_misses``).

    ``facts_state``: the project without its photos, with every label name. ``searched``: what the search that made the
    model recorded for it on the validation photos."""
    from . import inspection

    entry = stored_results.row(project, folder.name, entry)
    model = folder.name
    # What cannot be read of one model is unknown in its own row. The other rows do not depend on it.
    metrics = missed_evidence.or_unknown(project, model, lambda: recorded_metrics(project, folder, entry),
                                         {"val": None, "test": None})
    # This column is the record made at training, unlike the current-role replay in reports.
    recorded_state = recorded_role_state(project, entry, facts_state)
    # An unreadable snapshot falls back to empty photos. Never infer a past role from today's project.
    recorded_mode = None
    if project["task"] == "classification" and entry.get("manifestDigest") and recorded_state.get("photos"):
        recorded_mode = inspection.classification_mode(project, model, recorded_state, meta=meta)
    assessment = None
    if project["task"] == "classification" and recorded_mode != "sorting":
        from . import classification_assessment
        # Use the saved project criterion with the good label recorded for this column.
        assessment = missed_evidence.or_unknown(project, model, lambda: classification_assessment.read(
            project, facts_state, model, entry, recorded_roles=recorded_state))
    replayed = assessment and not assessment.unavailable(entry)
    kept = lambda split: missed_evidence.keep_misses(  # noqa: E731
        project, recorded_state, model, entry, assessment.facts(split), assessment)
    test = kept("test") if replayed else recorded_test_facts(project, folder, entry, recorded_state)
    if test and test["total"]:
        metrics["test"] = {**(metrics["test"] or {}), "total": test["total"],
                           "missed": test["missed"],
                           **({"missedLocations": test["missedLocations"]} if test.get("missedLocations") is not None else {})}
    if validation := searched:
        metrics["val"] = {**(metrics["val"] or {}),
                          **{k: validation.get(k) for k in ("total", "wrong", "missed", "falseRejects", "review")}}
        if validation.get("failed"):
            metrics["val"]["failed"] = validation["failed"]
        if metrics["val"]["total"] is None:
            metrics["val"]["total"] = (entry.get("splitCounts") or {}).get("val")
    shown = recorded_summary(request, project, folder, entry, recorded_state)
    evaluations = {"test": test}
    if shown and shown.get("split") in metrics:
        evaluations[shown["split"]] = shown
        recorded = dict(metrics[shown["split"]] or {})
        if shown.get("total") is not None:
            recorded["total"] = shown["total"]
        recorded["missed"] = shown["missed"]
        if shown.get("missedLocations") is not None:
            recorded["missedLocations"] = shown["missedLocations"]
        if recorded.get("total") is not None:
            recorded.setdefault("correct", None)
            recorded.setdefault("failed", None)
            metrics[shown["split"]] = recorded
    if assessment:
        for split in ("val", "test"):
            metric = metrics.get(split)
            if not metric:
                continue
            measured = kept(split)
            problem = assessment.unavailable(entry) if split == "test" else None
            if problem:
                # Keep the stored figure. Never show it as unmeasured or replace it with a replay.
                # The misclassified count needs the same replayed evaluation, so it is not added here.
                if metric.get("missed") is not None:
                    metric["notRecomputed"] = problem["unmatched"]
            else:
                metric["missed"] = measured["missed"] if measured and not metric.get("failed") else None
                if measured and not metric.get("failed") and measured["total"] == metric["total"]:
                    evaluations[split] = measured
                    metric["misclassifiedDefects"] = measured["misclassifiedDefects"]
            scores = assessment.scores(split)
            if scores and len(scores) == metric["total"] and not metric.get("failed") and metric.get("wrong") is None:
                metric["wrong"] = sum(truth != pred for truth, pred, _ in scores)
    if project["task"] == "detection":
        metrics["val"] = missed_evidence.or_unknown(
            project, model, lambda: detector_history(entry, folder, metrics["val"], project))
    return metrics, recorded_mode, recorded_state, assessment, evaluations


@router.get("/projects/{project_id}/models", responses=output.json_response(output.ModelsResponse),
            openapi_extra=policy("read"))
@listed_files.listing()
def project_models(project_id: str, request: Request, kind: ModelKind | None = None, limit: Limit = 100, offset: Offset = 0):
    """List completed models for warm start, comparison and inspection."""
    from . import evaluation_orientation, inspection, listed_use, model_binding, model_manifests, model_timing, model_use, photo_pages, routes, store
    from backend.engine.checkpoint_paths import trusted_job_dir

    project = routes._project(request)
    with store.project_lock(project), photo_pages.connection(project) as db:
        mark = store.catalogue_mark(project)  # So that what was asked of a row is kept for the next request.
        state, counts = photo_pages.metadata(db)
        state["jobs"] = photo_pages.records(db, "jobs")
    # The missed-defect counts need the label names but not the photos themselves.
    facts_state = store.without_photos(state, counts)
    default_kind = project_model_kind(project)
    kind = kind or default_kind
    if kind not in available_model_kinds(project):
        return dict(items=[], activeModelId=None)
    items = []
    pending_use = []
    legacy_searches = {}
    search_metrics = {}
    for jid, entry in state["jobs"].items():
        if entry["kind"] == "search":
            for candidate in entry.get("candidates", []):
                child = candidate.get("jobId")
                if child:
                    legacy_searches[child] = jid
                    if candidate.get("validation"):
                        search_metrics[child] = candidate["validation"]
    from backend.engine.training_recipes import recorded_pretrained_status
    from .display_names import display_zone, model_reference
    from .localization_gate import recorded_refusal

    zone = display_zone(request)
    ordered = sorted(state["jobs"].items(), key=lambda item: item[1].get("created_at", 0), reverse=True)
    for model, entry in ordered:
        if (entry["kind"] != "training" or job_model_kind(entry) != kind
                or entry.get("deletedAt") or entry.get("last_state") in (
            "failed",
            "stopped",
        )):
            continue
        if (
            entry.get("last_state") != "done"
            and routes._job_state_view(request, project, model, entry)["state"] != "done"
        ):
            continue
        folder = trusted_job_dir(model, project_models_dir=project["models_dir"])
        if not folder or folder.parent != Path(project["models_dir"]).resolve():
            continue
        if offset:
            offset -= 1
            continue
        if model_description.unreadable(project, model):
            items.append(model_description.unavailable_row(project, model, entry, kind, zone))
            if len(items) == limit:
                break
            continue
        meta_file = folder / (
            "patchcore-input.json"
            if project["task"] == "anomaly"
            else "model_meta.json"
        )
        entry = store.JobRow(entry)
        entry.mark = mark
        entry = stored_results.row(project, model, entry)
        meta = missed_evidence.or_unknown(
            project, model, lambda: stored_results.described(project, model, meta_file.name), {}
        ) if not meta_file.is_symlink() else {}
        metrics, recorded_mode, recorded_state, assessment, evaluations = listed_metrics(
            request, project, folder, entry, facts_state, meta=meta, searched=search_metrics.get(model))
        again = evaluation_orientation.required(project, model, entry, state=state)
        latest = model_binding.current_evaluation(project, model, entry, state)
        if latest:
            metrics = dict(val=None, test=latest["metrics"])
        elif not entry.damaged and (listed_files.awaited(folder) or
                                    not again and not model_binding.listed_evaluation(project, model, entry)):
            saved = evaluation_orientation.evaluation_of(entry)
            checking = listed_files.awaited(folder)
            again = dict(status="files", photos=0, unread=0, checking=checking, evaluatedAt=saved.get("evaluatedAt"),
                         canReevaluate=not checking and model_manifests.can_reevaluate(project, entry), reevaluatedAt=None)
        # An upgrade records files only as they are now. Show the losses known
        # from the earlier evaluation separately from the question of a pass.
        prior = ((entry.get(model_binding.NOTED) or {}).get("origin") == "upgrade"
                 and model_binding.EVALUATED not in (entry.get("evaluation") or {}))
        if again or prior and not latest:
            for split, metric in metrics.items():
                if not metric:
                    continue
                if not again and project["task"] == "classification" and split != (entry.get("evaluation") or {}).get("split"):
                    continue  # A replay of the validation scores, not the earlier evaluation.
                shown = dict(total=metric.get("total"), correct=None, failed=None) if again else dict(metric)
                if metric.get("missed"):
                    shown["earlierMissed"] = metric["missed"]
                if metric.get("missedLocations"):
                    shown["earlierMissedLocations"] = metric["missedLocations"]
                metrics[split] = shown
        items.append(
            dict(
                id=model,
                kind=kind,
                synthesisCounts=meta.get("synthesisCounts"),
                model=meta.get("recipe") or meta.get("backbone"),
                enhancement=meta.get("enhancement"),
                family=meta.get("family"),
                name=entry.get("displayName"),
                displayName=model_reference(project, model, entry=entry, zone=zone),
                note=entry.get("note"),
                trainingOptions=recorded_options(meta),
                pretrainedWeights=recorded_pretrained_status(meta) if project["task"] in ("detection", "segmentation") else None,
                pretrainedRequired=designation.needs_pretrained_file(project, model),
                inspectionRefusal=recorded_refusal(project, model, state),
                splitCounts=entry.get("splitCounts"),
                **({"inputFormatBlocked": True} if entry.get("inputFormatBlocked") else {}),
                canReevaluate=not entry.get("inputFormatBlocked") and model_manifests.can_reevaluate(project, entry),
                searchId=entry.get("searchId") or legacy_searches.get(model),
                validationOnly=bool(entry.get("validationOnly")),
                learningCheckFailed=(folder / CHECK_FAILED).is_file(),
                # None: trained before evaluations kept this record, so nobody counted.
                recordedMissesLeftOut=(entry.get("recordedMissesLeftOut") if project["task"] in missed_evidence.SUPPORTED
                                       else 0),
                **({"unreadResults": stored_results.kinds(entry.damaged)} if entry.damaged else {}),
                metrics=metrics,
                **({"currentEvaluation": latest} if latest else {}),
                modelUse=model_use.retested(project, facts_state, model, latest) if latest else (model_use.other_files(project, model, entry) if again else model_use.listed(
                    project, facts_state, folder, entry, assessment, recorded_state, recorded_mode, evaluations)),
                **({"evaluationRequired": again} if again else {}),
                recordedClassificationMode=recorded_mode,
                currentClassificationMode=inspection.classification_mode(project, model, facts_state, meta=meta),
                testPhotoUses=recorded_test_photo_uses(entry),
                speed=recorded_strength(entry, state["jobs"].get(entry.get("searchId") or legacy_searches.get(model)), model),
                createdAt=entry["created_at"],
                splitDigest=entry.get("splitDigest"), manifestDigest=entry.get("manifestDigest"), legacyModel=not bool(entry.get("manifestDigest")),
                warmStart=(not entry.get("inputFormatBlocked") and supports_warm_start(project["task"], meta.get("recipe"))
                           and (folder / "training.safetensors").is_file()),
                timing=model_timing.read(project, model),
            )
        )
        if project["task"] == "text_reading":
            recipe_file = folder / "recipe.json"
            if recipe_file.is_file() and not recipe_file.is_symlink():
                recipe = json.loads(recipe_file.read_text(encoding="utf-8"))
                items[-1].update(automatic=recipe.get("automatic"), parent=recipe.get("parent"),
                                 recognizer=recipe.get("recognizer"))
        if project["task"] in ("detection", "segmentation", "anomaly"):
            if not latest and not again and items[-1]["modelUse"] is None:
                pending_use.append((items[-1], folder, entry))
        if len(items) == limit:
            break
    listed_use.fill(request, project, facts_state, mark, pending_use)
    from .lifecycle import pending_model_cleanup
    deleted = {mid: entry for mid, entry in ordered
               if entry["kind"] == "training" and entry.get("deletedAt") and job_model_kind(entry) == kind}
    pending = pending_model_cleanup(project, deleted)
    return dict(items=items, activeModelId=active_model(project, state) if kind == default_kind else None,
                **({"pendingCleanup": pending} if pending else {}))


def detector_history(entry, folder, metric, project=None):
    """Do not fill a failed search or partial saved evaluation with zeros from the location table."""
    from .localization_gate import incomplete, limited_photos

    if "training" in stored_results.kinds(getattr(entry, "damaged", None) or ()):
        raise stored_results.Unread()
    saved = entry.get("frozenResults") or entry.get("resultSummary") or {}
    if not saved and folder is not None and project is not None:
        saved = stored_results.file(project, folder.name, "detection_evaluation.json") or {}
    total = saved.get("totalPhotos")
    if metric is None and total is None:
        return None
    result = {"total": total} if metric is None else dict(metric)
    if total and total == saved.get("defectivePhotos"):
        result["falseRejects"] = None
    if result.get("failed") or incomplete(saved):
        result.update(missed=None, missedLocations=None, falseRejects=None,
                      failed=max(result.get("failed") or 0, limited_photos(saved)) or None)
    return result


def _saved_results(project, folder, entry):
    from . import model_manifests, routes

    entry = stored_results.row(project, folder.name, entry)
    saved = entry.get("frozenResults") or entry.get("resultSummary") or entry.get("evaluation")
    task = project["task"]
    model_id = folder.name
    if saved is None:
        if (folder / "patch-results.json").is_file():
            from . import patch_family
            # Candidates are evaluated on the held-out cohort only when opening results.
            if entry.get("validationOnly"):
                return None
            saved = patch_family.results(project, model_id)
        elif task == "anomaly" and (folder / "anomaly-results.json").is_file():
            saved = routes._anomaly_results(project, model_id)
        elif task == "segmentation" and (folder / "segmentation-results.json").is_file():
            from . import segmentation
            saved = segmentation.results(project, model_id, model_manifests.model_state(project, model_id))
    return saved


def recorded_role_state(project, entry, state):
    """Read the same training roles for the list and the designation review."""
    from . import input_index

    if project["task"] == "classification" and entry.get("manifestDigest"):
        try:
            return dict(input_index.recorded_state(project, entry["manifestDigest"]), rolesOfTraining=True)
        except (ApiV2Error, OSError, ValueError, TypeError, KeyError):
            return dict(photos={}, explicit_roles=True)  # Never infer a historic verdict.
    return state


def recorded_test_facts(project, folder, entry, state):
    return recorded_test_evidence(project, folder, entry, state)[0]


def held_out_problem(project, folder, entry, state):
    """Why the recorded held-out result could not be recomputed from its rows, or None."""
    from . import classification_assessment

    try:
        assessment = classification_assessment.read(project, state, folder.name, entry)
        return assessment.unavailable(entry) if assessment else None
    except (ApiV2Error, OSError):
        return None


def recorded_test_evidence(project, folder, entry, state):
    """``(facts, problem)``: held-out facts, and why a recorded held-out result could not be recomputed.

    A replayed score record replaces the stored figures only when every held-out row was replayed.
    Otherwise the stored evaluation stands, so a replay never reads as fewer misses than the record.
    """
    from . import classification_assessment, designation

    problem = None
    try:
        assessment = classification_assessment.read(project, state, folder.name, entry)
        if assessment:
            problem = assessment.unavailable(entry)
            if not problem:
                return missed_evidence.keep_misses(project, state, folder.name, entry, assessment.facts("test"), assessment), None
        saved = _saved_results(project, folder, entry)
        if saved is None:
            return None, problem
        if project["task"] == "segmentation":
            from . import store
            from .localization_gate import counted_at
            saved = counted_at(saved, store.review_threshold(state))
        facts = designation.test_facts(project, state, saved)
        return missed_evidence.keep_misses(project, state, folder.name, entry, facts), problem
    except (ApiV2Error, OSError):
        return None, problem


def recorded_summary(request, project, folder, entry, state):
    """The missed-defect counts the result screen and the designation dialog show for this model."""
    from . import designation, evaluation_jobs

    if entry.get("inputFormatBlocked"):
        return None if missed_evidence.unreadable(project, folder.name, entry) else (
            designation.summarize(project, state, entry.get("frozenResults") or {}))
    if project["task"] in ("detection", "segmentation") and not (folder / "patch-results.json").is_file():
        # Their recall is derived when the results are read, so read them the same way.
        with evaluation_jobs.only_looking():
            try:
                return designation.validation_facts(request, project, state, folder.name)
            except ApiV2Error:   # not known yet, or a photo of its evaluation is another one
                return None
    try:
        saved = _saved_results(project, folder, entry)
        facts = designation.summarize(project, state, saved) if saved else None
        return missed_evidence.keep_misses(project, state, folder.name, entry, facts)
    except (ApiV2Error, OSError):
        return None


def recorded_metrics(project, folder, entry):
    task = project["task"]
    file = ("patch-results.json" if (folder / "patch.onnx").is_file() else
            "segmentation-results.json" if task == "segmentation" else
            "anomaly-results.json" if task == "anomaly" else None)
    out = {"val": None, "test": None}
    if file or (folder / "validation-only.json").is_file():
        if not file or not (folder / file).is_file():
            file = "validation-only.json"
        path = folder / file
        if not path.is_file() or path.is_symlink():
            return out
        rows = stored_results.file(project, folder.name, file)
        for split in out:
            sample = [row for row in rows if row["split"] == split]
            if sample:
                out[split] = dict(total=len(sample),
                                  correct=sum(r.get("truth") == r.get("prediction") for r in sample)
                                  if task == "classification" else None,
                                  failed=sum(r.get("score") is None for r in sample))
    else:
        evaluation = stored_results.row(project, folder.name, entry).get("evaluation") or {}
        split = evaluation.get("split")
        if split in out and evaluation.get("total") is not None:
            out[split] = dict(total=evaluation["total"], correct=evaluation.get("correct"), failed=None)
        if out["val"] is None and (scores := stored_results.file(project, folder.name, "validation_scores.json")) is not None:
            out["val"] = dict(total=len(scores), correct=None, failed=None)
    return out


class ModelDescription(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, max_length=120)
    note: str | None = Field(default=None, max_length=2000)
    # An explicit null means the editor saw a blank field. Omission preserves legacy PATCH clients.
    expectedName: str | None = Field(default=None, max_length=120)
    expectedNote: str | None = Field(default=None, max_length=2000)


@router.patch("/projects/{project_id}/models/{model_id}", responses=output.json_response(output.ModelDescriptionResponse),
              openapi_extra=policy("write", ModelDescription))
def describe_model(project_id: str, model_id: str, request: Request, body: ModelDescription):
    from . import routes, store

    project = routes._project(request)
    with store.project_lock(project):
        routes._model(request, project, model_id, kind="managed", require_files=False)
        with store.transaction(project) as state:
            entry = state["jobs"][model_id]
            for field, key in (("expectedName", "displayName"), ("expectedNote", "note")):
                if field in body.model_fields_set and getattr(body, field) != entry.get(key):
                    raise ApiV2Error(409, "model_description_conflict",
                                     "다른 곳에서 모델 이름이나 메모를 수정했습니다. 최신 값을 확인하십시오.")
            for field, key in (("name", "displayName"), ("note", "note")):
                if field in body.model_fields_set:
                    entry[key] = (getattr(body, field) or "").strip() or None
            return dict(id=model_id, name=entry.get("displayName"), note=entry.get("note"))
