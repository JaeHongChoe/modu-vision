"""Local procedural synthesis. Masks identify exactly the changed RGB pixels."""

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

KINDS = (
    "scratch",
    "crack",
    "spot",
    "stain",
    "chip",
    "dent",
    "discolouration",
    "particle",
)


# The isolated trainer reports only these codes through its progress stream.
SYNTHESIS_FAILURES = {
    "synthesis_empty": "학습에 반영할 수 있는 합성 불량이 없습니다.",
    "synthesis_no_donor": "학습용 사진에서 붙여넣을 실제 불량 영역을 찾지 못했습니다.",
}


def synthesis_unavailable(code):
    print(f"MODU_SYNTHESIS_FAILURE {code}", flush=True)
    if code == "synthesis_no_donor":
        raise ValueError("학습 분할에 사용 가능한 기증 결함이 없습니다.")
    raise ValueError("학습 양품과 관심 영역에서 생성된 결함이 없습니다.")


class InvisibleDefect(ValueError):
    """Blending and quantization yielded an unchanged source tile."""


def synthesize(rgb, rng, kind, size, contrast, blur, orientation, roi=None, donor=None):
    """Composite in original pixel coordinates inside an exclusive xyxy rectangle."""
    h, w = rgb.shape[:2]
    l, t, r, b = roi or (0, 0, w, h)
    if not (0 <= l < r <= w and 0 <= t < b <= h and 3 <= size <= min(r - l, b - t)):
        raise ValueError("결함 크기와 관심 영역을 확인하십시오.")
    if kind not in KINDS or not (0 < contrast <= 1 and 0 <= blur <= 16):
        raise ValueError("결함 생성 설정을 확인하십시오.")
    x = int(rng.integers(l, r - size + 1))
    y = int(rng.integers(t, b - size + 1))
    base = rgb[y : y + size, x : x + size].astype(float)
    s = size - 1
    if donor is None:
        shape = Image.new("L", (size, size))
        draw = ImageDraw.Draw(shape)
        if kind in ("scratch", "crack"):
            points = [
                (
                    i * s / 6,
                    s * (0.5 + (rng.uniform(-0.2, 0.2) if kind == "crack" else 0)),
                )
                for i in range(7)
            ]
            draw.line(points, fill=255, width=max(1, size // 18))
            if kind == "crack":
                draw.line(
                    [points[3], (0.72 * s, 0.2 * s)], fill=220, width=max(1, size // 30)
                )
        elif kind in ("chip", "particle"):
            draw.polygon(
                [
                    (s * 0.08, s * 0.4),
                    (s * 0.3, s * 0.08),
                    (s * 0.8, s * 0.2),
                    (s * 0.94, s * 0.64),
                    (s * 0.5, s * 0.91),
                ],
                fill=255,
            )
        else:
            draw.ellipse((0.06 * s, 0.18 * s, 0.94 * s, 0.82 * s), fill=255)
        shape = shape.rotate(orientation, resample=Image.Resampling.BILINEAR)
        if kind in ("stain", "discolouration", "dent"):
            blur = max(blur, size / 9)
        alpha = (
            np.asarray(shape.filter(ImageFilter.GaussianBlur(blur)), dtype=float) / 255
        )
        ink = np.zeros_like(base) if base.mean() > 120 else np.full_like(base, 255)
        if kind == "dent":
            ink[:, size // 2 :] = 255 - ink[:, size // 2 :]
        elif kind == "discolouration":
            ink[:] = rng.permutation([40, 150, 230])
    else:
        src, mask = donor
        if src.shape[:2] != mask.shape or not mask.any():
            raise ValueError("기증 결함 마스크가 필요합니다.")
        ys, xs = np.nonzero(mask)
        box = (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1)

        def transform(im):
            return (
                im.crop(box)
                .resize((size, size), Image.Resampling.BILINEAR)
                .rotate(orientation, resample=Image.Resampling.BILINEAR)
            )

        shape = transform(Image.fromarray(np.uint8(mask > 0) * 255))
        alpha = (
            np.asarray(shape.filter(ImageFilter.GaussianBlur(blur)), dtype=float) / 255
        )
        reference = src[~mask.astype(bool)]
        source_mean = (
            reference.mean(axis=0) if reference.size else src.mean(axis=(0, 1))
        )
        ink = (
            np.asarray(transform(Image.fromarray(src)))
            + base.mean(axis=(0, 1))
            - source_mean
        )
    out = rgb.copy()
    blended = base + contrast * alpha[..., None] * (ink - base)
    out[y : y + size, x : x + size] = np.rint(blended).clip(0, 255).astype(np.uint8)
    exact = np.any(out != rgb, axis=2).astype(np.uint8)
    if not exact.any():
        raise InvisibleDefect("합성 후 변경된 픽셀이 없습니다.")
    return out, exact


def donors(recipe, policy, rng):
    """Take at most one compact labelled component per training photo, bounded overall."""
    if policy["mode"] != "mixed" or not policy.get("pasteFraction"):
        return []
    if recipe["task"] != "segmentation":
        raise ValueError("붙여넣기에는 픽셀 마스크가 필요합니다.")
    from scipy import ndimage

    pool = []
    rows = [r for r in recipe["rows"] if r[2] == "train"]
    for index in rng.permutation(len(rows)):
        path, target = rows[index][:2]
        with Image.open(target) as im:
            labels = np.asarray(im)
        classes = np.unique(labels)
        classes = classes[(classes > 0) & (classes < 255)]
        if not len(classes):
            continue
        cls = int(rng.choice(classes))
        components, n = ndimage.label(labels == cls)
        instance = int(rng.integers(1, n + 1))
        ys, xs = ndimage.find_objects(components)[instance - 1]
        if max(ys.stop - ys.start, xs.stop - xs.start) > 1024:
            continue
        ys = slice(max(0, ys.start - 8), min(labels.shape[0], ys.stop + 8))
        xs = slice(max(0, xs.start - 8), min(labels.shape[1], xs.stop + 8))
        with Image.open(path) as im:
            src = np.array(
                im.crop((xs.start, ys.start, xs.stop, ys.stop)).convert("RGB")
            )
        pool.append((src, components[ys, xs] == instance, cls))
        if len(pool) >= 32:
            break
    if not pool:
        synthesis_unavailable("synthesis_no_donor")
    return pool


def sample(image, policy, rng, pool=(), roi=None, cls=1):
    roi = roi or (0, 0, image.shape[1], image.shape[0])
    lo, hi = policy.get("size", [8, 48])
    hi = min(hi, roi[2] - roi[0], roi[3] - roi[1])
    if hi < lo:
        raise ValueError("결함보다 작은 관심 영역입니다.")
    kind = rng.choice(policy.get("kinds", KINDS))
    donor = None
    if pool and rng.random() < policy.get("pasteFraction", 0):
        src, mask, cls = pool[int(rng.integers(len(pool)))]
        donor = (src, mask)
    out, mask = synthesize(
        image,
        rng,
        kind,
        int(rng.integers(lo, hi + 1)),
        rng.uniform(*policy.get("contrast", [0.15, 0.8])),
        rng.uniform(*policy.get("blur", [0, 2])),
        rng.uniform(*policy.get("orientation", [0, 180])),
        roi,
        donor,
    )
    return out, mask * cls, donor is not None


def tile_roi(policy, photo_size, tile):
    """Intersect a normalized photo ROI with a native-pixel tile in local coordinates."""
    w, h = photo_size
    l, t, r, b = policy.get("roiFraction", [0, 0, 1, 1])
    x, y, right, bottom = tile
    return (
        max(0, int(np.ceil(w * l)) - x),
        max(0, int(np.ceil(h * t)) - y),
        min(right, int(w * r)) - x,
        min(bottom, int(h * b)) - y,
    )


def count_regions(labels):
    """Count 8-connected instances within each semantic value of a real mask."""
    from scipy import ndimage

    return sum(
        ndimage.label(labels == value, np.ones((3, 3), dtype=bool))[1]
        for value in np.unique(labels)
        if 0 < value < 255
    )


def training_sample(image, policy, rng, pool=(), roi=None, cls=1):
    for _ in range(4):
        try:
            return sample(image, policy, rng, pool, roi, cls)
        except InvisibleDefect:
            continue
    return None
