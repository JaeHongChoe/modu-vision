"""Read the provenance markers written by v2's image generators."""
import io
import stat
from functools import lru_cache

from PIL import Image

from .errors import ApiV2Error
from .photo_format import representation_error


# The formats behind the accepted file names (dataset_loaders.SUPPORTED_IMAGE_EXTENSIONS; MPO is a camera JPEG).
# Pillow picks a decoder from the content, not the name, so an EPS, PSD or other file named .png would otherwise
# reach that format's decoder when the photo is loaded (the EPS decoder runs Ghostscript). Checked after open,
# which reads only the header, and before any pixel is decoded.
ACCEPTED_FORMATS = frozenset({"PNG", "JPEG", "MPO", "BMP", "TIFF", "WEBP"})
INPUT_GUIDANCE = {
    "unsupported_depth": "사진의 밝기 범위를 확인한 뒤 학습과 검사에 같은 기준으로 변환한 8비트 사진을 사용하십시오.",
    "multiple_frames": "한 파일에 사진이 여러 장 있습니다. 모든 사진을 한 장씩 나누어 저장한 뒤 다시 시도하십시오.",
}


@lru_cache(maxsize=8192)
def _header_issue(path, identity):
    with Image.open(path) as image:
        return representation_error(image)


def stored_issue(path):
    """Recognize older high-depth and multi-photo inputs without decoding their pixels."""
    try:
        info = path.lstat()
        if stat.S_ISREG(info.st_mode):
            return _header_issue(path, (info.st_dev, info.st_ino, info.st_ctime_ns, info.st_size))
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        # Missing or unreadable originals retain their existing recovery and audit paths.
        pass
    return None


def issue_of(data):
    """``stored_issue`` of bytes that the caller holds already."""
    try:
        with Image.open(io.BytesIO(data)) as image:
            return representation_error(image)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return None


def require_original(image):
    if image.format not in ACCEPTED_FORMATS:
        raise ApiV2Error(422, "unsupported_format", "PNG, JPEG, BMP, TIFF, WebP 사진만 사용할 수 있습니다.")
    if image.info.get("modu.enhanced"):
        raise ApiV2Error(422, "derived_image", "원본 사진을 사용하십시오.")
    if image.info.get("modu.synthetic"):
        raise ApiV2Error(422, "synthetic", "합성 사진은 원본으로 사용할 수 없습니다.")
    if reason := representation_error(image):
        raise ApiV2Error(422, reason, INPUT_GUIDANCE[reason])


def require_original_bytes(data):
    try:
        with Image.open(io.BytesIO(data)) as image:
            require_original(image)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        pass  # The caller's existing inference path handles malformed input.
