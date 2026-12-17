"""Catalogue metadata for the isolated, offline anomaly recipes."""

from dataclasses import dataclass
from hashlib import file_digest
from pathlib import Path

if __package__:
    from .dense_backbones import BACKBONES
else:
    from dense_backbones import BACKBONES


@dataclass(frozen=True)
class AnomalyRecipe:
    method: str
    display_name: str
    backbone: str
    filename: str
    sha256: str
    weight_source: str
    epochs: int


def verify_weights(path, checksum):
    with Path(path).open("rb") as stream:
        actual = file_digest(stream, "sha256").hexdigest()
    if actual != checksum:
        raise ValueError("Anomaly backbone checksum mismatch")
    return Path(path)


def _resnet(method, title, epochs):
    backbone, filename, checksum = BACKBONES["patch_resnet18"]
    return AnomalyRecipe(method, title, backbone, filename, checksum,
                         "https://huggingface.co/timm/resnet18.a1_in1k", epochs)


RECIPES = {
    "anomalib_padim": _resnet("padim", "PaDiM 위치별 정상 분포", 1),
    "anomalib_fastflow": _resnet("fastflow", "FastFlow 정상 분포", 8),
    "anomalib_stfpm": _resnet("stfpm", "STFPM 특징 비교", 8),
    "anomalib_reverse_distillation": _resnet("reverse_distillation", "Reverse Distillation 특징 복원", 8),
    "anomalib_dinomaly": AnomalyRecipe(
        "dinomaly", "Dinomaly S 특징 복원", "dinov2reg_vit_small_14", "dinov2_vits14_reg4_pretrain.pth",
        "f433177089a681826f849f194ece3bb48f4d63fb38d32fc837e3dc7a4e5641fb",
        "https://dl.fbaipublicfiles.com/dinov2/dinov2_vits14/dinov2_vits14_reg4_pretrain.pth", 8),
}

RECIPES["anomalib_dinomaly_b"] = AnomalyRecipe(
    "dinomaly_b", "Dinomaly B 특징 복원", "dinov2reg_vit_base_14",
    "dinov2_vitb14_reg4_pretrain.pth",
    "73182a088cf94833c94b1666d1c99e02fe87e2007bff57b564fb6206e25dba71",
    "https://dl.fbaipublicfiles.com/dinov2/dinov2_vitb14/dinov2_vitb14_reg4_pretrain.pth", 8,
)
for size, reconstruction in (("s", "dinomaly"), ("b", "dinomaly_b")):
    weights = RECIPES["anomalib_" + reconstruction]
    method = "anomalydino_" + size
    RECIPES["anomalib_" + method] = AnomalyRecipe(
        method, f"DINOv2 {size.upper()} 최근접 양품 패치", weights.backbone,
        weights.filename, weights.sha256, weights.weight_source, 1,
    )
