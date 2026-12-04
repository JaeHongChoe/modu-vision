"""Public model capabilities; no models, data or credentials are loaded here."""
from __future__ import annotations

from functools import lru_cache
from importlib.util import find_spec


@lru_cache(maxsize=1)
def _device_kinds() -> tuple:
    """Devices this computer's runtime can use; MPS is offered only on macOS where it is available (S1-05)."""
    from backend.contracts.capabilities import local_device_kinds
    return tuple(local_device_kinds())


def model_family_catalog():
    from backend.engine.automated_trials import _RUNNERS
    from backend.engine.execution_recipe import support_matrix
    execution=support_matrix()
    definitions = [
        ("classification", "이미지 분류", "DINOv3", ["dinov3_vits16", "dinov3_vitb16", "resnet18", "convnext_tiny", "efficientnet_b0"], "dinov3_vits16", "클래스별 이미지와 서로 분리된 train/val/test", True, "weight_initialization", ["timm"]),
        ("segmentation", "영역 분할", "DINOv3", ["dinov3_vits16", "dinov3_vitb16", "unet"], "dinov3_vits16", "픽셀 마스크 또는 LabelMe polygon", True, "weight_initialization", ["timm"]),
        ("detection", "객체 검출", "YOLO", ["yolo26n", "yolo26s", "fasterrcnn"], "yolo26n", "객체 bbox 또는 LabelMe·COCO 검출 라벨", True, "weight_initialization", ["ultralytics"]),
        ("anomaly", "이상탐지", "PaDiM / PatchCore / DINOv3 합성 결함", ["padim", "patchcore", "dino_synthetic"], "padim", "정상 학습 이미지와 독립 시험 데이터; 영역 평가는 정답 마스크 필요", True, "statistical_refit", []),




    ]
    families = []
    for task, label, model, architectures, default, prerequisite, remote, continuation, dependencies in definitions:
        missing = [name for name in dependencies if find_spec(name) is None]
        families.append({
            "task": task, "label": label, "model": model,
            "architectures": architectures, "default_architecture": default,
            "prerequisite": prerequisite, "remote_training": task in _RUNNERS,
            "continuation": continuation,
            "devices": list(_device_kinds()),
            "stages": ["label", "train", "evaluate", "flow", "export"],
            "dependencies": dependencies, "missing_dependencies": missing,
            "quality_approved": False,
            "automated_training": True,
            "execution": execution[task],
        })
        if task == 'anomaly':
            families[-1]['methods'] = [
                {'method': kind, 'architectures': [kind], 'continuation': 'statistical_refit',
                 'prerequisite': '정상 학습 이미지로 특징 통계를 구성합니다.', 'dependencies': [], 'missing_dependencies': []}
                for kind in ('padim', 'patchcore')
            ] + [{'method': 'dino_synthetic', 'architectures': ['dinov3_vits16', 'dinov3_vitb16', 'dinov3_vitl16'],
                  'continuation': 'weight_initialization', 'map_semantics': 'patch_score',
                  'prerequisite': '정상 원본에서 합성 결함 패치를 학습합니다. 실제 NG는 평가에만 사용합니다. 점수 맵은 픽셀 정답 마스크가 아닙니다.',
                  'dependencies': ['timm', 'safetensors', 'huggingface_hub'],
                  'missing_dependencies': [name for name in ('timm', 'safetensors', 'huggingface_hub') if find_spec(name) is None]}]
    return {"families": families, "schema_version": 1}
