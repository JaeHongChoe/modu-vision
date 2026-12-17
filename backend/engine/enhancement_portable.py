"""Portable RGB8 image enhancement for the server and exported packages."""

import cv2
import numpy as np
from PIL import Image, ImageDraw
from scipy import fft


VERSION = 1
MAX_PIXELS = 100_000_000


def mark_derived(image):
    """Add a provenance strip below the photo without painting over any inspected pixels."""
    narrow = image.width < 120
    strip = Image.new("RGB", (64, 32) if narrow else (min(image.width, 320), 18), "#17212f")
    draw = ImageDraw.Draw(strip)
    if narrow:
        draw.text((2, 1), "ENHANCED", fill="white")
        draw.text((2, 16), "DERIVED", fill="white")
    else:
        draw.text((6, 2), "ENHANCED / DERIVED", fill="white")
    # A full-resolution package can contain a very wide line-scan photo.
    width = min(1600, image.width)
    height = max(1, min(round(width * strip.height / strip.width), MAX_PIXELS // image.width))
    marker = strip.resize((width, height), Image.Resampling.LANCZOS)
    marked = Image.new("RGB", (image.width, image.height + height), "#17212f")
    marked.paste(image)
    marked.paste(marker, (0, image.height))
    return marked


def check_size(height, width, scale=1):
    if height < 1 or width < 1 or height * width * scale**2 > MAX_PIXELS:
        raise ValueError("화질 개선의 최대 출력은 1억 픽셀입니다.")


def _rgb8(value):
    return np.rint(np.clip(value, 0, 255)).astype(np.uint8)


def _wiener(image, sigma, regularization):
    radius = max(2, round(sigma * 4))
    kernel = cv2.getGaussianKernel(radius * 2 + 1, sigma, cv2.CV_32F).ravel()
    h, w = image.shape[:2]
    padded_shape = (h + 2 * radius, w + 2 * radius)

    def transfer(length):
        axis = np.zeros(length, np.float32)
        axis[:radius + 1] = kernel[radius:]
        axis[-radius:] = kernel[:radius]
        return axis

    response = fft.fft(transfer(padded_shape[0]))[:, None] * fft.rfft(transfer(padded_shape[1]))
    inverse = response.conj() * (1 + regularization) / (abs(response)**2 + regularization)
    output = np.empty_like(image)
    for channel in range(3):
        padded = np.pad(image[:, :, channel].astype(np.float32), radius, mode="edge")
        restored = fft.irfft2(fft.rfft2(padded) * inverse, s=padded_shape)
        output[:, :, channel] = _rgb8(restored[radius:radius+h, radius:radius+w])
    return output


def tiled(image, session, scale, *, tile=192, halo=32):
    """Crop context around each tile and stitch its core in native coordinates."""
    height, width = image.shape[:2]
    check_size(height, width, scale)
    if tile < 1 or halo < 0:
        raise ValueError("잘못된 화질 개선 타일 설정입니다.")
    output = np.empty((height * scale, width * scale, 3), np.uint8)
    for y in range(0, height, tile):
        for x in range(0, width, tile):
            bottom, right = min(y + tile, height), min(x + tile, width)
            top_ctx, left_ctx = max(0, y - halo), max(0, x - halo)
            patch = image[top_ctx:bottom + halo, left_ctx:right + halo]
            data = patch.transpose(2, 0, 1)[None].astype(np.float32) / 255
            value, = session.run(["restored"], {"image": data})
            shape = (1, 3, patch.shape[0] * scale, patch.shape[1] * scale)
            if value.shape != shape or not np.isfinite(value).all():
                raise ValueError("화질 개선 모델의 출력이 올바르지 않습니다.")
            ys = slice((y - top_ctx) * scale, (bottom - top_ctx) * scale)
            xs = slice((x - left_ctx) * scale, (right - left_ctx) * scale)
            output[y*scale:bottom*scale, x*scale:right*scale] = _rgb8(
                value[0, :, ys, xs].transpose(1, 2, 0) * 255
            )
    return output


def apply(image, recipe, session=None):
    if recipe.get("version") != VERSION:
        raise ValueError("화질 개선 레시피 버전을 확인하십시오.")
    src = np.asarray(image)
    if src.ndim != 3 or src.shape[2] != 3 or src.dtype != np.uint8:
        raise ValueError("RGB8 사진이 필요합니다.")
    method = recipe["method"]
    h, w = src.shape[:2]
    scale = recipe["scale"]
    check_size(h, w, scale)
    if method == "denoise":
        bgr = cv2.cvtColor(src, cv2.COLOR_RGB2BGR)
        strength = recipe["strength"]
        filtered = cv2.fastNlMeansDenoisingColored(bgr, None, strength, strength, 7, 21)
        return cv2.cvtColor(filtered, cv2.COLOR_BGR2RGB)
    if method == "deblur":
        return _wiener(src, recipe["sigma"], recipe["regularization"])
    if method == "clahe":
        lab = cv2.cvtColor(src, cv2.COLOR_RGB2LAB)
        lab[:, :, 0] = cv2.createCLAHE(recipe["clipLimit"], (8, 8)).apply(lab[:, :, 0])
        return cv2.cvtColor(lab, cv2.COLOR_LAB2RGB)
    if method == "flat_field":
        field = np.float32(recipe["referenceGrid"]).reshape(3, 3)
        reference = cv2.resize(field, (w, h), interpolation=cv2.INTER_LINEAR)
        return _rgb8(src * np.clip(np.median(field) / reference, .5, 2.)[:, :, None])
    if method == "illumination":
        return _rgb8((np.float32(src) / 255)**recipe["gamma"] * 255)
    if method == "sharpen":
        blurred = cv2.GaussianBlur(src, (0, 0), recipe["sigma"])
        amount = recipe["strength"]
        return cv2.addWeighted(src, 1 + amount, blurred, -amount, 0)
    if method in ("bicubic", "lanczos"):
        interpolation = cv2.INTER_CUBIC if method == "bicubic" else cv2.INTER_LANCZOS4
        return cv2.resize(src, (w * scale, h * scale), interpolation=interpolation)
    if method in ("realesrnet", "restoration"):
        if session is None:
            raise ValueError("화질 개선 ONNX 파일이 필요합니다.")
        return tiled(src, session, scale)
    raise ValueError("지원하지 않는 화질 개선 방식입니다.")
