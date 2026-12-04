"""Recipe capabilities shared by the advanced controls and admission checks."""

import json
import os
import subprocess
from pathlib import Path
from math import isclose
from typing import Literal

from .paging import Limit, Offset
from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field

from backend.engine.dense_backbones import BACKBONES
from backend.engine.anomalib_recipes import RECIPES as ANOMALY_RECIPES
from backend.engine.training_recipes import SOURCES
from backend.assistant.catalogue import policy
from backend.api.v2.errors import ApiV2Error
from . import response_models as output
from .model_kind import ModelKind, active_model, available_model_kinds, job_model_kind, project_model_kind

router = APIRouter()
MODELS = {
    "classification": ("efficientnet_b0", "efficientnet_b3"),
    "detection": ("yolox_tiny", "yolox_s"),
    "segmentation": ("segnext_t", "segnext_s"),
    "anomaly": ("resnet18.a1_in1k", "resnet34.a1_in1k", "wide_resnet50_2.racm_in1k", *ANOMALY_RECIPES),
}
FROZEN_BINARY_MAX_TRAIN_PHOTOS = 5195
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
    "detection": "결함 상자 위치",
    "segmentation": "결함 경계 마스크",
    "anomaly": "양품 타일과의 차이",
}
DISPLAY_NAMES = {
    **{key: recipe.display_name for key, recipe in ANOMALY_RECIPES.items()},
    "efficientnet_b0": "분류 경량형",
    "efficientnet_b3": "분류 정밀형",
    "rfdetr_nano_obb": "RF-DETR Nano 회전 박스 (실험용)",
    "oriented_yolox_tiny": "회전 박스 탐지 (실험용)",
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


from .synthesis_options import Synthesis


class Advanced(BaseModel):
    synthesis: Synthesis | None = None
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    unfreezeBlocks: int | None = None
    patchSize: int | None = None
    stride: int | None = None
    model: str | None = None
    splitRatios: list[float] | None = Field(default=None, min_length=3, max_length=3)
    featureBudget: Literal[1, 2] | None = None
    inputMode: Literal["auto", "whole", "tile", "combined"] | None = None
    inputSize: int | None = None
    tileSize: int | None = None
    tileOverlap: int | None = None
    epochs: int | None = None
    patience: int | None = None
    batchSize: int | None = None
    learningRate: float | None = None
    seed: int | None = None
    augmentation: Literal["none", "standard", "strong"] | None = None
    classWeights: dict[str, float] | None = None
    pretrained: bool | None = None
    warmStart: str | None = Field(
        default=None, pattern=r"^job_[A-Za-z0-9][A-Za-z0-9_-]{0,119}$"
    )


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
    if task in ("segmentation", "detection"):
        result.update(tileSize=[0, 256, 512, 640, 768, 1024], tileOverlap=[0, 384])
    result.update(classWeights=[0.01, 100.0])
    return result


def frozen_available():
    return Path(os.getenv("MODU_ANOMALY_PYTHON", "")).is_file() and available("resnet18.a1_in1k")


def catalogue_recipes(task):
    return (*MODELS[task], "oriented_yolox_tiny") if task=="detection" else MODELS[task]


def dense_epochs(photos, device):
    """Give small detection sets enough optimizer updates at batch four."""
    from math import ceil

    steps = max(1, ceil(photos / 4))
    budget = 700 if device.startswith("cuda") else 250
    return max(10, min(50, ceil(budget / steps)))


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
            return Path(os.environ["MODU_ANOMALY_WEIGHTS"]).with_name(filename).is_file()
    if model == "wide_resnet50_2.racm_in1k":
        configured = os.getenv("MODU_ANOMALY_WEIGHTS")
        return bool(configured and Path(configured).with_name("wide_resnet50_2.racm_in1k.safetensors").is_file())
    if model in ANOMALY_RECIPES:
        configured = os.getenv("MODU_ANOMALY_WEIGHTS")
        return bool(configured and Path(configured).with_name(ANOMALY_RECIPES[model].filename).is_file())
    if model in ("yolox_tiny", "segnext_t"):
        from backend.engine.training_recipes import weight_state
        return weight_state(model, cache) == "verified"
    if model in CACHE_FILES:
        return (cache / CACHE_FILES[model]).is_file()
    if model in MODELS["anomaly"]:
        configured = os.getenv("MODU_ANOMALY_WEIGHTS")
        if configured:
            path = Path(configured)
            return (
                path
                if model.startswith("resnet18")
                else path.with_name("resnet34.a1.safetensors")
            ).is_file()
    return False


@router.get("/projects/{project_id}/training/catalogue", responses=output.json_response(output.CatalogueResponse),
            openapi_extra=policy("read"))
def training_catalogue(project_id: str, request: Request, speed: Literal["fast", "precise"] = "fast"):
    from . import store
    from .routes import TrainingBody, _project, _pretrained, _training_preview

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
        entries.append(
            dict(
                model=model,
                typicalUse=USES[task],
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
                    source=ANOMALY_RECIPES[model].weight_source if model in ANOMALY_RECIPES else SOURCES.get(model),
                ),
                pretrainedAvailable=available(model),
                pretrainedChoices=(
                    [True]
                    if anomaly
                    else [False, True]
                    if model in CACHE_FILES and _pretrained(task)
                    else [False]
                ),
                warmStart=not anomaly,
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
        oriented.update(typicalUse="길쭉한 부품의 축 정렬 (실험용)", weightLicence=dict(status="unused",name=None,source=None),warmStart=False)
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
        for model in PATCH_MODELS:
            backbone = BACKBONES[model][0]
            installed = Path(os.getenv("MODU_ANOMALY_PYTHON","")).is_file()
            entries.append(dict(model=model,typicalUse="실험용. 결함 위치를 칠한 사진이 충분할 때 원본 해상도에서 결함 위치 후보를 표시합니다. 실제 사진 시험에서는 기본 모델보다 낫다는 근거를 얻지 못했습니다.",engineAvailable=installed,
                                trainable=installed and available(backbone),ranges=PATCH_RANGES,
                                pretrainedChoices=[True],pretrainedAvailable=available(backbone),warmStart=False,
                                augmentationLevels=None,measurement=None,
                                codeLicence=dict(status="approved",name="Apache-2.0",source="https://github.com/huggingface/pytorch-image-models/blob/main/LICENSE"),
                                weightLicence=dict(status="approved",name="Apache-2.0",source="https://huggingface.co/timm/"+backbone)))
    has_inspection_training = any(j["kind"] == "training" and job_model_kind(j) == "inspection"
                                  for j in state["jobs"].values())
    for entry in entries:
        model = entry["model"]
        entry["displayName"] = DISPLAY_NAMES[model]
        values = dict.fromkeys(entry["ranges"])
        custom = state.get("customSplit")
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
            values.update(
                epochs=defaults.get("epochs"), batchSize=defaults.get("batch_size"),
                inputSize=None if task == "segmentation" else defaults.get(
                    "input_size", 224 if task == "classification" else None
                ),
                augmentation="standard", seed=472,
                patience=5 if task == "classification" else 10 if task == "detection" else None,
                learningRate={"yolox_s": .001, "yolox_tiny": .001, "oriented_yolox_tiny": .0002, "efficientnet_b3": .01,
                              "segnext_t": .001, "segnext_s": .001}.get(model, .0049),
            )
        if custom:
            values["splitRatios"] = custom["ratios"]
        elif task == "classification" and model not in PATCH_MODELS:
            total = sum(bool(p.get("label")) for p in state["photos"].values())
            values["splitRatios"] = [.7, .15, .15] if total >= 30 else [.75, .25, 0]
        values["pretrained"] = model == "rfdetr_nano_obb" or anomaly or model in PATCH_MODELS or (model in CACHE_FILES and _pretrained(task))
        values["warmStart"] = None
        if model in PATCH_MODELS or task == "segmentation":
            entry["synthesis"] = Synthesis.model_json_schema()
        entry["defaults"] = values
    default = MODELS[task][0]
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
        entries[0]["typicalUse"] = ("원클릭 PatchCore는 사용 가능한 GPU 메모리가 6 GiB 이상이고 허용된 가중치가 있으면 "
                                    "Wide-ResNet-50-2를 사용합니다. 나머지 서버는 ResNet-18을 사용합니다.")
    if task == "classification":
        installed = frozen_available()
        if defaults.get("frozen_backbone"):
            default = "frozen_resnet18"
        elif not installed:
            entries[0]["typicalUse"] += " · 동결 특징 엔진 또는 가중치 미설치로 기본 분류기를 사용합니다."
        entries.append(dict(model="frozen_resnet18", displayName="동결 특징 분류",
                            typicalUse=(f"이진 분류의 학습 사진 {FROZEN_BINARY_MAX_TRAIN_PHOTOS:,}장까지 검증한 동결 특징 분류기입니다. "
                                        "그보다 큰 프로젝트와 다중 불량 분류는 기존 학습 방식을 사용합니다. "
                                        "다중 불량 분류의 기본값으로 채택하려면 실제 불량 종류별 독립 시험에서 재현율·미검·과검·재검을 "
                                        "기존 모델의 여러 시드와 비교해야 합니다. 위치 설명·이어 학습은 지원하지 않습니다."),
                            engineAvailable=Path(os.getenv("MODU_ANOMALY_PYTHON", "")).is_file(),
                            trainable=installed, ranges={}, defaults={}, pretrainedAvailable=available("resnet18.a1_in1k"),
                            pretrainedChoices=[True], warmStart=False, augmentationLevels=None, measurement=None,
                            codeLicence=dict(status="approved", name="Apache-2.0 / BSD-3-Clause",
                                             source="https://github.com/scikit-learn/scikit-learn/blob/main/COPYING"),
                            weightLicence=dict(status="approved", name="Apache-2.0", source=SOURCES["resnet18.a1_in1k"])))
    return dict(task=task, default=default, models=entries)


def invalid(message):
    raise ApiV2Error(422, "invalid_training_option", message)


def rfdetr_installation():
    return tuple(Path(os.getenv(key, "")).is_file() for key in
                 ("MODU_RFDETR_OBB_PYTHON", "MODU_RFDETR_OBB_WEIGHTS"))


def rfdetr_ranges():
    return dict(inputSize=[384], epochs=[1, 200], batchSize=[2, 32], splitRatios=[0, 1])


def resolve(task, options, defaults, device, *, enforce_memory=True):
    values = options.model_dump(exclude_none=True)
    model = values.pop("model", MODELS[task][0])
    if model == "frozen_resnet18" and task == "classification":
        if values not in ({}, {"pretrained": True}) or not frozen_available():
            invalid("동결 분류기는 서버 가중치가 필요하며 학습 옵션을 지원하지 않습니다.")
        return dict(model=model, pretrained=True)
    if model == "oriented_yolox_tiny" and values.get("warmStart"):
        invalid("회전 모델은 처음부터 학습합니다.")
    native_obb = model == "rfdetr_nano_obb" and task == "detection"
    if native_obb and not all(rfdetr_installation()):
        invalid("서버에 RF-DETR 회전 엔진과 사전학습 파일이 필요합니다.")
    patch = model in PATCH_MODELS and task != "anomaly"
    if not native_obb and not patch and model not in catalogue_recipes(task):
        invalid("이 작업에서 지원하지 않는 모델입니다.")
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
                and (model not in CACHE_FILES or not defaults.get("pretrained"))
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
        result.setdefault(
            "pretrained", bool(defaults["pretrained"] and model in CACHE_FILES)
        )
        if "warmStart" in result:
            if values.get("pretrained"):
                invalid("이전 모델 가중치와 외부 사전학습 가중치 중 하나만 선택하십시오.")
            result["pretrained"] = False
        result.setdefault("augmentation", "standard")
        if enforce_memory and device.startswith("cuda"):
            check_memory(task, *memory_inputs(task, result, defaults), device)
    return result


def memory_inputs(task, options, defaults):
    return (
        options.get("batchSize", defaults["batch_size"]),
        options.get("inputSize", defaults.get("input_size", 224 if task == "classification" else max(SIZES[task]))),
    )


def memory_estimate(task, batch, size, device):
    index = int(device.partition(":")[2] or 0)
    try:
        free = int(
            subprocess.check_output(
                [
                    os.environ["MODU_GETITUNE_PYTHON"],
                    "-I",
                    "-c",
                    "import sys, torch; print(torch.cuda.mem_get_info(int(sys.argv[1]))[0])",
                    str(index),
                ],
                timeout=30,
                text=True,
                encoding="utf-8",
            )
        )
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        raise ApiV2Error(
            503, "memory_unknown", "GPU 가용 메모리를 확인할 수 없습니다."
        ) from exc
    estimate = 2 * 1024**3 + batch * size**2 * (
        12000 if task == "segmentation" else 7000
    )
    limit = free * 4 // 5
    return dict(estimatedBytes=estimate, availableBytes=free, limitBytes=limit, fits=estimate <= limit)


def check_memory(task, batch, size, device):
    if not memory_estimate(task, batch, size, device)["fits"]:
        invalid("GPU 메모리 여유가 부족합니다. 배치 또는 입력 크기를 줄이십시오.")


def split_digest(state):
    import hashlib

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
    ]
    return hashlib.sha256(json.dumps(rows).encode()).hexdigest()


class Comparison(BaseModel):
    model_config = ConfigDict(extra="forbid")
    models: list[str] = Field(min_length=2, max_length=5)


@router.put(
    "/projects/{project_id}/models/{model_id}/active", response_model=output.ActivatedModel,
    openapi_extra=policy("write")
)
def activate_model(project_id: str, model_id: str, request: Request):
    from . import routes, store

    project = routes._project(request)
    with store.project_lock(project):
        routes._model(request, project, model_id)
        with store.transaction(project) as state:
            current = active_model(project,state)
            if current and current != model_id and state["jobs"][model_id].get("usedFieldCandidates") and state.get("fieldComparisons",{}).get(model_id,{}).get("activeModelId") != current:
                raise ApiV2Error(409,"field_comparison_required","사용 중인 모델과 고정 평가셋에서 먼저 비교하십시오.")
            state["activeModelId"] = model_id
    return {"activeModelId": model_id}


def compare(request, project, models, split=None, policy_snapshot=None):
    from . import model_manifests, routes, store

    if len(models) != len(set(models)):
        invalid("비교할 모델을 서로 다르게 선택하십시오.")
    snapshots, metrics, digests = [], [], []
    for model in models:
        routes._model(request, project, model)
        job = store.job_entry(project, model)
        digest = job.get("manifestDigest")
        if not digest:
            raise ApiV2Error(409, "different_split", "학습 입력 기록이 없어 비교할 수 없습니다.",
                             details={"comparability": "not_comparable", "legacyModel": True})
        state = model_manifests.model_state(project, model)
        selected = split or ("test" if any(p.get("split") == "test" for p in state["photos"].values()) else "val")
        cohort = {pid: p for pid, p in state["photos"].items() if p.get("split") == selected}
        snapshots.append((selected, cohort))
        digests.append(digest)
        cache_key = "selection" if split == "val" else selected
        cached = job.get("comparisonScores", {}).get(cache_key)
        if cached is None:
            cached = _score(request, project, [model], selected, state, ranking_candidates=split == "val")
            with store.edit_job(project,model) as entry:
                entry.setdefault("comparisonScores", {})[cache_key] = cached
        metrics.append(cached)
    first_split, first = snapshots[0]
    keys = {(pid, p["sha256"]) for pid, p in first.items()}
    if any(s != first_split or {(pid, p["sha256"]) for pid, p in cohort.items()} != keys
           for s, cohort in snapshots[1:]):
        raise ApiV2Error(409, "different_split", "평가 사진 구성이 달라 비교할 수 없습니다.",
                         details={"comparability": "not_comparable"})
    changes = [pid for pid in first if any(model_manifests.truth(cohort[pid]) != model_manifests.truth(first[pid])
                                           for _, cohort in snapshots[1:])]
    return {**metrics[0], "models": [r["models"][0] for r in metrics],
            "comparability": "same_manifest" if len(set(digests)) == 1 else "same_photos",
            "manifestDigests": digests, "differentLabelPhotos": len(changes),
            "differentLabels": sum(len(set.union(*(set(model_manifests.truth(cohort[pid])) for _, cohort in snapshots))
                                        - set.intersection(*(set(model_manifests.truth(cohort[pid])) for _, cohort in snapshots))) for pid in changes),
            "rankingAllowed": not changes, "canReevaluate": first_split == "test"}


def _score(request, project, models, split, state, ranking_candidates=False):
    import time
    from . import model_manifests, routes, store, verdict
    from backend.engine.getitune_runtime import classifier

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
    normal = verdict.normal_classes(
        store.all_labels(state), store.normal_names(state), None
    )
    entries = []
    for model in models:
        root = Path(project["models_dir"]) / model
        task = project["task"]
        if ranking_candidates and (root / "validation-only.json").is_file():
            entries.append(validation_metrics(project, model, root, state))
            continue
        entry = state["jobs"].get(model, {})
        evaluation = entry.get("evaluation") or {}
        if task == "classification" and evaluation.get("split") == split and not entry.get("enhancement"):
            predictions = {r["photoId"]:r for r in evaluation.get("predictionRows",[]) if r.get("prediction")}
            if predictions.keys() >= set(ids) and not (root / "patch.onnx").exists():
                from backend.api.routes_evaluation import _evaluation_class_semantics
                runtime = classifier(model, root.parent)
                metadata = runtime.metadata if runtime else {"classes":(evaluation.get("confusion") or {}).get("labels",[])}
                classes = metadata.get("classes") or store.all_labels(state)
                roles = _evaluation_class_semantics(metadata,"classification")["roles"]
                policy_normal = verdict.normal_classes(classes,store.normal_names(state),roles)
                policy = routes._validation_policy(runtime,state) or {}
                threshold = store.review_threshold(state)
                missed = rejected = review = wrong = 0
                for pid in ids:
                    truth = state["photos"][pid]["label"]
                    pred = predictions[pid]["prediction"]
                    cutoff = policy.get("effectiveThreshold" if pred in policy_normal else "effectiveDefectThreshold",threshold)
                    decision = verdict.verdict(pred,predictions[pid]["confidence"],policy_normal,cutoff)
                    if decision == "OK" and policy.get("reviewAllNormal"):
                        decision = "REVIEW"
                    missed += truth not in normal and decision == "OK"
                    rejected += truth in normal and decision == "NG"
                    review += decision == "REVIEW"
                    wrong += truth != pred
                entries.append(dict(modelId=model,total=len(ids),photoIdsHash=photo_digest,
                                    missed=missed if normal else None,falseRejects=rejected if normal else None,
                                    review=review,wrong=wrong,msPerPhoto=None,
                                    sizeBytes=sum(p.stat().st_size for p in root.glob("*.onnx"))))
                continue
        if task in ("segmentation", "anomaly"):
            finish_evidence(project, root, task)
        from backend.engine.patch_runtime import load
        runtime = load(root)
        if runtime is None and task == "classification":
            runtime = classifier(model, root.parent)
        if runtime is None and task == "detection":
            from backend.engine.getitune_detection import Detector

            runtime = Detector(project, model)
        oriented_rows = []
        missed = rejected = review = wrong = 0
        start = time.monotonic()
        for photo in photos:
            result = routes._predict(
                request,
                project,
                model,
                model_manifests.object_path(project, photo["sha256"]).read_bytes(),
                photo["name"],
                policy_state=state,
                runtime=runtime,
            )
            if result.get("alignment") is not None:
                classes = runtime.meta["classes"]
                truth = [dict(rotated=b["rotated"],category_id=classes.index(b["cls"])+1)
                         for b in photo["boxes"] if b.get("rotated") and b["cls"] in classes]
                oriented_rows.append((truth,result["boxes"]))
            decision = result["verdict"]
            defect = (
                bool(photo.get("boxes"))
                if task == "detection"
                else bool(photo.get("defectPixels"))
                if task == "segmentation"
                else photo["label"] != "good"
                if task == "anomaly"
                else photo["label"] not in normal
            )
            missed += defect and decision == "OK"
            rejected += not defect and decision == "NG"
            review += decision == "REVIEW"
            wrong += task == "classification" and photo["label"] != result.get("prediction")
        extra = {}
        if oriented_rows:
            from backend.engine.oriented_metrics import summarize
            extra["orientedMetrics"] = summarize(oriented_rows,runtime.meta["classes"])
            extra["orientedMetrics"]["candidateFloor"] = "inspection_policy"
        inspection = task != "classification" or bool(normal)
        entries.append(
            dict(
                **extra,modelId=model,
                total=len(photos),
                photoIdsHash=photo_digest,
                missed=missed if inspection else None,
                falseRejects=rejected if inspection else None,
                review=review,
                wrong=wrong if task == "classification" else None,
                msPerPhoto=1000 * (time.monotonic() - start) / len(photos),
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
    return evaluation_jobs.run(project,"comparison",fn,request,project,body.models)


class Search(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    maxRuns: int = Field(ge=2, le=4)
    candidates: list[Advanced] | None = Field(default=None, min_length=2, max_length=4)


@router.post(
    "/projects/{project_id}/training/search", status_code=202, responses=output.json_response(output.JobResponse, 202),
    openapi_extra=policy("compute", Search)
)
async def search_models(project_id: str, request: Request, body: Search):
    """Train within the requested run budget and rank only on validation photos."""
    from . import routes, search_jobs

    project = routes._project(request)
    task = project["task"]
    if task in ("text_reading", "image_enhancement"):
        invalid("이 과제는 후보 탐색을 지원하지 않습니다.")
    available_models = [m for m in MODELS[task] if task != "anomaly" or available(m)]
    if task=="detection" and body.candidates is None:
        photos = store.read_state(project)["photos"].values()
        labels = [b for p in photos if p.get("reviewed") for b in p.get("boxes",[])]
        if labels and all(b.get("rotated") for b in labels):
            available_models.append("oriented_yolox_tiny")
    candidates = (
        body.candidates
        or [
            Advanced(model=m, inputSize=s)
            for s in SIZES[task]
            for m in available_models
        ][: body.maxRuns]
    )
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

    return await run_in_threadpool(search_jobs.submit, request, project, candidates, body.maxRuns)


def apply_split(project, state, ratios, seed):
    """Stratify whole exact-duplicate/part groups before any crops or tiles exist."""
    import random
    from collections import defaultdict
    from .anomaly import part_groups

    task = project["task"]
    photos = {
        pid: p
        for pid, p in state["photos"].items()
        if (
            p.get("reviewed")
            if task in ("segmentation", "detection")
            else p.get("label")
        )
    }
    groups = defaultdict(list)
    for ids in part_groups(photos):
        if task in ("classification", "anomaly"):
            names = sorted({photos[pid]["label"] for pid in ids})
        elif task == "detection":
            names = sorted({b["cls"] for pid in ids for b in photos[pid]["boxes"]})
        else:
            names = sorted({c for pid in ids for c in photos[pid]["defectPixels"]})
        groups[tuple(names)].append(ids)
    rng = random.Random(seed)
    assigned = {}
    frozen = state.get("frozenTrainingSplits", {})
    prior = any(j["kind"] == "training" for j in state["jobs"].values())
    for names, items in sorted(groups.items()):
        rng.shuffle(items)
        targets = list(ratios)
        if task == "anomaly" and "defect" in names:
            targets[0] = 0
        counts = [0, 0, 0]
        splits = ("train", "val", "test")
        pending = []
        for ids in items:
            existing = {frozen[photos[pid]["sha256"]] for pid in ids
                        if photos[pid].get("sha256") in frozen}
            if prior and not frozen:
                existing.update(photos[pid]["split"] for pid in ids if photos[pid].get("split"))
            if not existing:
                pending.append(ids)
                continue
            if len(existing) != 1 or not targets[splits.index(next(iter(existing)))]:
                invalid("기존 학습에 사용한 사진 그룹의 분할과 충돌합니다.")
            split = existing.pop()
            counts[splits.index(split)] += 1
            assigned.update(dict.fromkeys(ids, split))
        for ids in pending:
            n = sum(counts) + 1
            best = max(
                (i for i in range(3) if targets[i]),
                key=lambda i: n * targets[i] / sum(targets) - counts[i],
            )
            if n == 1 and targets[0] > 0:
                best = 0
            counts[best] += 1
            assigned.update(dict.fromkeys(ids, splits[best]))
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
    from . import anomaly, store
    from backend.engine.segmentation_runtime import assessment

    rows = json.loads((root / "validation-only.json").read_text(encoding="utf-8"))
    if project["task"] == "anomaly":
        cfg = json.loads((root / "patchcore-input.json").read_text(encoding="utf-8"))
        facts = anomaly.assessment(rows, state, model, cfg.get("targetReviewShare"))
        pairs = [
            (r["label"] == "defect", anomaly.decision(r["score"], facts)) for r in rows
        ]
    else:
        pairs = [
            (r["defective"], r["verdict"])
            for r in assessment(rows, store.review_threshold(state))["photos"]
        ]
    from hashlib import sha256

    ids = sorted(r["photoId"] for r in rows)
    return dict(
        modelId=model,
        total=len(rows),
        photoIdsHash=sha256(json.dumps(ids, separators=(",", ":")).encode()).hexdigest(),
        missed=sum(ng and v == "OK" for ng, v in pairs),
        falseRejects=sum(not ng and v == "NG" for ng, v in pairs),
        review=sum(v == "REVIEW" for _, v in pairs),
        wrong=None,
        msPerPhoto=None,
        sizeBytes=sum(p.stat().st_size for p in root.glob("*.onnx")),
    )


from threading import Lock

_evidence_lock = Lock()


def finish_evidence(project, root, task):
    from threading import Event
    from . import store

    if not root or not (root / "validation-only.json").is_file():
        return
    with _evidence_lock:
        if (root / f"{task}-results.json").is_file():
            return
        if task == "segmentation":
            from backend.engine.segmentation_runtime import evaluate

            recipe = json.loads(
                (root / "getitune-input.json").read_text(encoding="utf-8")
            )
            evaluate(root, recipe, Event())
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

    defaults = config.config_overrides or {}
    if defaults.get("engine") not in ("getitune", "anomalib"):
        invalid("제품 엔진에서만 고급 학습을 사용할 수 있습니다.")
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
        samples = json.loads((source / "samples.json").read_text(encoding="utf-8"))
        names = samples["classes"]
    if advanced.model in PATCH_MODELS and project["task"]=="classification":
        if advanced.synthesis and len(names)==1 and names == defaults.get("normal_classes"):
            defect_name = advanced.synthesis.targetClass or "결함"
            if defect_name in names:
                invalid("양품과 합성 결함의 이름이 같습니다.")
            names.append(defect_name)
        if len(names)!=2 or len(defaults.get("normal_classes",[]))!=1:
            invalid("양품 이름표 하나와 불량 이름표 하나가 필요합니다.")
    if advanced.synthesis and project["task"] == "segmentation" and advanced.model not in PATCH_MODELS:
        if advanced.synthesis.targetClass not in names[1:]:
            invalid("합성 결함에 대응하는 프로젝트 클래스를 선택하십시오.")
    if advanced.classWeights is not None and set(advanced.classWeights) != set(names):
        invalid("가중치 이름은 모든 학습 클래스와 일치해야 합니다.")
    if advanced.warmStart:
        if validation_only and state["jobs"].get(advanced.warmStart, {}).get(
            "splitDigest"
        ) != split_digest(state):
            invalid(
                "탐색에서 이전 가중치는 동일한 분할로 학습한 모델만 사용할 수 있습니다."
            )
        routes._model(request, project, advanced.warmStart, kind="inspection")
        folder = Path(project["models_dir"]) / advanced.warmStart
        if not (folder / "training.safetensors").is_file():
            invalid("이전 모델에 이어 학습할 가중치가 없습니다.")
        contract = json.loads((folder / "model_meta.json").read_text(encoding="utf-8"))[
            "trainingContract"
        ]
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
    from .anomaly import part_groups

    frozen = state.get("frozenTrainingSplits", {})
    for photo in state["photos"].values():
        before = frozen.get(photo.get("sha256"))
        if before and photo.get("split") and photo["split"] != before:
            invalid("이전에 학습한 사진의 분할이 바뀌었습니다. 새 프로젝트에서 학습하십시오.")
    for ids in part_groups(state["photos"]):
        subsets = {state["photos"][pid].get("split") for pid in ids} - {None}
        if len(subsets) > 1:
            invalid(
                "같은 부품 또는 중복 사진이 분할을 넘습니다. 그룹을 묶은 분할 비율을 선택하십시오."
            )
    defaults["validation_only"] = validation_only
    defaults["advanced"] = resolved
    if "pretrained_weights" in defaults and not resolved["pretrained"] and (
        advanced.pretrained is False or advanced.warmStart or resolved["model"] not in ("yolox_tiny", "segnext_t")
    ):
        defaults["pretrained_weights"] = dict(used=False, reason="disabled")


@router.get("/projects/{project_id}/models", responses=output.json_response(output.ModelsResponse),
            openapi_extra=policy("read"))
def project_models(project_id: str, request: Request, kind: ModelKind | None = None, limit: Limit = 100, offset: Offset = 0):
    """List completed models for warm start, comparison and inspection."""
    from . import model_manifests, photo_pages, routes, store
    from backend.engine.checkpoint_paths import trusted_job_dir

    project = routes._project(request)
    with store.project_lock(project), photo_pages.connection(project) as db:
        state, _ = photo_pages.metadata(db)
        state["jobs"] = photo_pages.records(db, "jobs")
    default_kind = project_model_kind(project)
    kind = kind or default_kind
    if kind not in available_model_kinds(project):
        return dict(items=[], activeModelId=None)
    items = []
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
    from .display_names import model_name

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
            and routes._training_view(request, project, model)["state"] != "done"
        ):
            continue
        folder = trusted_job_dir(model, project_models_dir=project["models_dir"])
        if not folder or folder.parent != Path(project["models_dir"]).resolve():
            continue
        if offset:
            offset -= 1
            continue
        meta_file = folder / (
            "patchcore-input.json"
            if project["task"] == "anomaly"
            else "model_meta.json"
        )
        meta = (
            json.loads(meta_file.read_text(encoding="utf-8"))
            if meta_file.is_file() and not meta_file.is_symlink()
            else {}
        )
        metrics = recorded_metrics(project, folder, entry)
        if validation := search_metrics.get(model):
            metrics["val"] = {**(metrics["val"] or {}),
                              **{k: validation.get(k) for k in ("total", "wrong", "missed", "falseRejects", "review")}}
            if metrics["val"]["total"] is None:
                metrics["val"]["total"] = (entry.get("splitCounts") or {}).get("val")
        items.append(
            dict(
                id=model,
                kind=kind,
                synthesisCounts=meta.get("synthesisCounts"),
                model=meta.get("recipe") or meta.get("backbone"),
                enhancement=meta.get("enhancement"),
                family=meta.get("family"),
                name=entry.get("displayName"),
                displayName=model_name(project["task"], entry, meta.get("recipe") or meta.get("backbone")),
                note=entry.get("note"),
                trainingOptions=meta.get("trainingOptions") or meta.get("advanced") or None,
                pretrainedWeights=recorded_pretrained_status(meta) if project["task"] in ("detection", "segmentation") else None,
                splitCounts=entry.get("splitCounts"),
                canReevaluate=model_manifests.can_reevaluate(project, entry),
                searchId=entry.get("searchId") or legacy_searches.get(model),
                validationOnly=bool(entry.get("validationOnly")),
                metrics=metrics,
                speed=entry.get("speed"),
                createdAt=entry["created_at"],
                splitDigest=entry.get("splitDigest"), manifestDigest=entry.get("manifestDigest"), legacyModel=not bool(entry.get("manifestDigest")),
                warmStart=(folder / "training.safetensors").is_file(),
            )
        )
        if project["task"] == "text_reading":
            recipe_file = folder / "recipe.json"
            if recipe_file.is_file() and not recipe_file.is_symlink():
                recipe = json.loads(recipe_file.read_text(encoding="utf-8"))
                items[-1].update(automatic=recipe.get("automatic"), parent=recipe.get("parent"),
                                 recognizer=recipe.get("recognizer"))
        if len(items) == limit:
            break
    return dict(items=items, activeModelId=active_model(project, state) if kind == default_kind else None)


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
        rows = json.loads(path.read_text(encoding="utf-8"))
        for split in out:
            sample = [row for row in rows if row["split"] == split]
            if sample:
                out[split] = dict(total=len(sample),
                                  correct=sum(r["truth"] == r["prediction"] for r in sample)
                                  if task == "classification" else None,
                                  failed=sum(r.get("score") is None for r in sample))
    else:
        evaluation = entry.get("evaluation") or {}
        split = evaluation.get("split")
        if split in out and isinstance(evaluation.get("total"), int):
            out[split] = dict(total=evaluation["total"], correct=evaluation.get("correct"), failed=None)
        scores = folder / "validation_scores.json"
        if out["val"] is None and scores.is_file() and not scores.is_symlink():
            out["val"] = dict(total=len(json.loads(scores.read_text(encoding="utf-8"))),
                              correct=None, failed=None)
    return out


class ModelDescription(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, max_length=120)
    note: str | None = Field(default=None, max_length=2000)


@router.patch("/projects/{project_id}/models/{model_id}", responses=output.json_response(output.ModelDescriptionResponse),
              openapi_extra=policy("write", ModelDescription))
def describe_model(project_id: str, model_id: str, request: Request, body: ModelDescription):
    from . import routes, store

    project = routes._project(request)
    with store.project_lock(project):
        routes._model(request, project, model_id, kind="managed")
        with store.transaction(project) as state:
            entry = state["jobs"][model_id]
            for field, key in (("name", "displayName"), ("note", "note")):
                if field in body.model_fields_set:
                    entry[key] = (getattr(body, field) or "").strip() or None
            return dict(id=model_id, name=entry.get("displayName"), note=entry.get("note"))
