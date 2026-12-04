"""Open source images used for display, geometry and inference."""
from pathlib import Path

from PIL import Image

IMAGE_OPEN_ERRORS = (OSError, ValueError, SyntaxError, Image.DecompressionBombError)
# Failures intrinsic to the bytes. Transient I/O errors such as a vanished file are separate.
UNDECODABLE_IMAGE_ERRORS = (Image.UnidentifiedImageError, ValueError, SyntaxError, Image.DecompressionBombError)

RETIRED_IMAGE_MESSAGE = "DICOM 이미지 지원이 종료되었습니다. PNG 또는 JPEG 이미지를 사용하세요."


def is_retired_image(path):
    return Path(path).suffix.lower() in {'.dcm', '.dicom'}


def open_source_image(path):
    if is_retired_image(path):
        raise ValueError(RETIRED_IMAGE_MESSAGE)
    return Image.open(path)
