"""Identity and source terms of the only supported third-party checkpoint."""

import hashlib
from pathlib import Path

WEIGHTS_REV = "e500e0f0d4f4b0ccb900d1b65442568ef382d6cf"
WEIGHTS_NAME = "RealESRNet_x4plus.safetensors"
WEIGHTS_SHA256 = "4ac13640362bcb4e8e3b2d8e437a1eb089cf61777597b1b702eb4a348195e59b"
WEIGHTS_SOURCE = f"https://huggingface.co/kornia/real_esrgan/blob/{WEIGHTS_REV}/{WEIGHTS_NAME}"
WEIGHTS_LICENCE = f"https://huggingface.co/kornia/real_esrgan/blob/{WEIGHTS_REV}/LICENSE"


def sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def check_weights(path):
    if sha256(path) != WEIGHTS_SHA256:
        raise ValueError("RealESRNet 가중치 SHA-256이 일치하지 않습니다.")
