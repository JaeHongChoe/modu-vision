"""Read the provenance markers written by v2's image generators."""
import io

from PIL import Image

from .errors import ApiV2Error


def require_original(image):
    if image.info.get("modu.enhanced"):
        raise ApiV2Error(422, "derived_image", "원본 사진을 사용하십시오.")
    if image.info.get("modu.synthetic"):
        raise ApiV2Error(422, "synthetic", "합성 사진은 원본으로 사용할 수 없습니다.")


def require_original_bytes(data):
    try:
        with Image.open(io.BytesIO(data)) as image:
            require_original(image)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        pass  # The caller's existing inference path handles malformed input.
