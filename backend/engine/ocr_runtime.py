"""Portable inference for the pinned PaddleOCR Korean mobile ONNX pair."""

import hashlib
import io
import json
import math
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort
import yaml
from PIL import Image, ImageOps

ASSETS = {
    "rec.onnx": "92f0b7785e64fc9090106a241cf4c1eb97472824558272751b88a2a4476d3a08",
    "rec.yml": "f757fa1c40e99edcf27e9cce879b93eb2a51fa46f5ef39095689b8c37dd75998",
    "det.onnx": "a431985659dc921974177a95adcfbb90fd9e51989a5e04d70d0b75f597b6e61d",
}


SERVER_ASSETS = {
    "server_det.onnx": "10803475a591f7dc623e24670fb5752ec94d39a1f8cf069aac1b6f0ce19cfc85",
    "server_rec.onnx": "d9dc333c9c7b042c6dffb8e33d72b6f65c9c1d463d0a3c2f78174fea55e94752",
    "server_rec.yml": "2c719dba044c4e2228aef8ff92f5f575394d75d24c16de096a33b7cfd902f66d",
}


def files(detector, recognizer):
    prefix = lambda choice: "server_" if choice == "server" else ""
    return [
        prefix(detector) + "det.onnx",
        prefix(recognizer) + "rec.onnx",
        prefix(recognizer) + "rec.yml",
    ]


@lru_cache(maxsize=4)
def load(
    directory,
    provider="CPUExecutionProvider",
    detector="mobile",
    recognizer="mobile",
    tuned=None,
    digest=None,
):
    root = Path(directory)
    if provider not in ort.get_available_providers():
        raise ValueError("실행 장치를 사용할 수 없습니다.")
    det, rec, config = files(detector, recognizer)
    if tuned:
        rec = str(Path(tuned).resolve())
    hashes = {**ASSETS, **SERVER_ASSETS}
    if tuned:
        hashes[rec] = digest
    for name in (det, rec, config):
        with (root / name).open("rb") as source:
            if hashlib.file_digest(source, "sha256").hexdigest() != hashes[name]:
                raise ValueError("OCR 설치 파일이 다릅니다.")
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    options.log_severity_level = 3

    def session(name):
        model = ort.InferenceSession(str(root / name), options, providers=[provider])
        if provider not in model.get_providers():
            raise ValueError("실행 장치 초기화 실패")
        return model

    alphabet = yaml.safe_load((root / config).read_text(encoding="utf-8"))[
        "PostProcess"
    ]["character_dict"]
    return session(det), session(rec), [""] + alphabet + [" "]


def detect(image, session):
    h, w = image.shape[:2]
    scale = 960 / max(h, w)
    size = tuple(max(32, round(v * scale / 32) * 32) for v in (w, h))
    small = cv2.resize(image, size).astype("float32") / 255
    small -= np.array([0.485, 0.456, 0.406], dtype="float32")
    small /= np.array([0.229, 0.224, 0.225], dtype="float32")
    prob = session.run(None, {"x": small.transpose(2, 0, 1)[None]})[0][0, 0]
    if not np.isfinite(prob).all():
        raise ValueError("문자 위치 점수 오류")
    contours, _ = cv2.findContours(
        (prob > 0.3).astype("uint8"), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
    )
    boxes = []
    for contour in contours:
        x, y, width, height = cv2.boundingRect(contour)
        if min(width, height) < 3 or prob[y : y + height, x : x + width].mean() < 0.45:
            continue
        pad = 0.3 * min(width, height)
        boxes.append(
            [
                max(0, int((x - pad) * w / size[0])),
                max(0, int((y - pad) * h / size[1])),
                min(w, math.ceil((x + width + pad) * w / size[0])),
                min(h, math.ceil((y + height + pad) * h / size[1])),
            ]
        )
    if len(boxes) > 64:
        raise ValueError("영역 수 초과")
    return sorted(boxes, key=lambda b: (b[1], b[0]))


def input_tensor(crop):
    h, w = crop.shape[:2]
    width = math.ceil(48 * w / h)
    if width > 3200:
        raise ValueError("문자 영역이 너무 깁니다.")
    tensor = np.zeros((1, 3, 48, max(width, 320)), dtype=np.float32)
    resized = cv2.resize(crop, (width, 48)).astype("float32") / 127.5 - 1
    tensor[0, :, :, :width] = resized.transpose(2, 0, 1)
    return tensor


def recognize(crop, session, alphabet, trim_edges=True):
    tensor = input_tensor(crop)
    probs = session.run(None, {"x": tensor})[0][0]
    if (
        probs.shape[1] != len(alphabet)
        or not np.isfinite(probs).all()
        or probs.min() < 0
        or probs.max() > 1
    ):
        raise ValueError("문자 점수 오류")
    text, scores, previous = [], [], 0
    for row in probs:
        token = int(row.argmax())
        if token and token != previous:
            text.append(alphabet[token])
            scores.append(float(row[token]))
        previous = token
    # A generous region leaves blank paper beside the characters, which the recognizer reads as spaces. Those
    # edge spaces are not part of the marking and would fail every format or length rule, so drop them (and
    # their scores). Spaces between characters stay. Readers recorded before this rule keep their decoding:
    # their thresholds were calibrated with the edge spaces counted.
    while trim_edges and text and text[-1].isspace():
        text.pop()
        scores.pop()
    while trim_edges and text and text[0].isspace():
        text.pop(0)
        scores.pop(0)
    return "".join(text), scores


def enhance(crop, embossed=False, *, sparse=False):
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY).astype(np.float32)
    # Remove the slowly varying background separately for each scanline.
    relief = gray - np.median(gray, axis=1, keepdims=True)
    if embossed:
        # Opposite shadows above and below a raised stroke represent its vertical derivative.
        relief = np.cumsum(relief, axis=0)
        relief -= np.linspace(0, 1, len(relief), dtype=np.float32)[:, None] * relief[-1]
    lo, hi = np.percentile(relief, [1, 99])
    if sparse and not embossed and hi - lo < 1:
        # Wide margins can put every stroke outside the global 1–99% interval.
        foreground = relief[np.abs(relief) >= 1]
        if foreground.size >= 16:
            lo, hi = np.percentile(foreground, [1, 99])
            lo, hi = min(lo, 0), max(hi, 0)
    if hi - lo < 1:
        return crop
    gray = np.uint8(np.clip((relief - lo) * 255 / (hi - lo), 0, 255))
    if np.median(gray) < 128:
        gray = 255 - gray
    gray = cv2.GaussianBlur(gray, (3, 3), 0.8)
    _, mask = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
    # Fit the line to the occupied pixels only for nearly horizontal text.
    points = cv2.findNonZero(mask)
    if points is not None:
        (_, _), (w, h), angle = cv2.minAreaRect(points)
        if w < h:
            angle -= 90
        if 0.4 < abs(angle) <= 5:
            hh, ww = gray.shape
            transform = cv2.getRotationMatrix2D((ww / 2, hh / 2), angle, 1)
            gray = cv2.warpAffine(
                gray, transform, (ww, hh), borderMode=cv2.BORDER_REPLICATE
            )
            mask = cv2.warpAffine(mask, transform, (ww, hh))
        x, y, w, h = cv2.boundingRect(mask)
        margin = max(2, round(h * 0.12))
        gray = gray[
            max(0, y - margin) : y + h + margin, max(0, x - margin) : x + w + margin
        ]
    return cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)


def read_crop(crop, session, alphabet, enhanced, *, sparse=False, trim_edges=True):
    original = recognize(crop, session, alphabet, trim_edges)
    if not enhanced:
        return original
    candidates = [original]
    for embossed in (False, True):
        candidates.append(recognize(enhance(crop, embossed, sparse=sparse), session, alphabet, trim_edges))
    return max(candidates, key=lambda item: min(item[1], default=0))


def reading_options(policy_version, rule):
    """How a line is read for one policy version and one rule. The line, the training variants and the accuracy
    reported for a tuned reader all ask here, so the reported accuracy describes what the line reads."""
    return dict(
        sparse=policy_version == 3 and rule.get("expected") is not None,
        trim_edges=policy_version == 3,
    )


def satisfies(text, rule):
    if not any(value is not None for value in rule.values()):
        return None
    if rule.get("expected") is not None and text != rule["expected"]:
        return False
    if rule.get("length") is not None and len(text) != rule["length"]:
        return False
    if rule.get("allowed") and any(c not in rule["allowed"] for c in text):
        return False
    # Format mask: # is an ASCII digit, @ an uppercase ASCII letter, other characters literal.
    if pattern := rule.get("pattern"):
        if len(text) != len(pattern) or not all(
            ("0" <= c <= "9" if p == "#" else "A" <= c <= "Z" if p == "@" else c == p)
            for c, p in zip(text, pattern)
        ):
            return False
    if rule.get("checksum") == "luhn":
        if len(text) < 2 or not text.isascii() or not text.isdecimal():
            return False
        digits = [int(c) * (1 + i % 2) for i, c in enumerate(reversed(text))]
        return sum(d - 9 if d > 9 else d for d in digits) % 10 == 0
    return True


def predict(data, recipe, directory, provider="CPUExecutionProvider"):
    try:
        det, rec, alphabet = load(
            directory,
            provider,
            recipe.get("detector", "mobile"),
            recipe.get("recognizer", "mobile"),
            recipe.get("tuned"),
            recipe.get("digest"),
        )
        with Image.open(io.BytesIO(data)) as source:
            image = np.ascontiguousarray(
                np.asarray(ImageOps.exif_transpose(source).convert("RGB"))[:, :, ::-1]
            )
        h, w = image.shape[:2]
        regions = recipe["regions"]
        if recipe["automatic"]:
            boxes = detect(image, det)
        elif [w, h] == recipe["size"]:
            boxes = [r["box"] for r in regions]
        else:
            return dict(verdict="REVIEW", readings=[], reason="reference_size_changed")
        complete = len(boxes) == len(regions)
        policy_version = recipe.get("policyVersion")
        readings = []
        for i, (x, y, right, bottom) in enumerate(boxes):
            rule = regions[i]["rule"] if complete else {}
            text, scores = read_crop(
                image[y:bottom, x:right], rec, alphabet, recipe.get("enhanced", False),
                **reading_options(policy_version, rule),
            )
            confidence = min(scores, default=0)
            ok = satisfies(text, rule) if complete and text else None
            if ok is None and complete and text and policy_version in (2, 3):
                ok = True
            threshold = (
                regions[i].get("threshold", recipe.get("threshold"))
                if complete
                else None
            )
            verdict = "REVIEW"
            if threshold is not None and confidence > threshold and ok is not None:
                verdict = (
                    "OK"
                    if ok
                    else "NG"
                    if confidence > (0.95 if recipe.get("enhanced") else threshold)
                    else "REVIEW"
                )
            readings.append(
                dict(
                    text=text,
                    characterConfidence=scores,
                    confidence=confidence,
                    box=[x, y, right, bottom],
                    verdict=verdict,
                )
            )
        verdicts = {r["verdict"] for r in readings}
        verdict = (
            "NG"
            if "NG" in verdicts
            else "OK"
            if complete and verdicts == {"OK"}
            else "REVIEW"
        )
        return dict(
            verdict=verdict,
            readings=readings,
            reason=None if complete else "region_count_changed",
        )
    except Exception:
        return dict(
            verdict="REVIEW",
            readings=[],
            reason="ocr_engine_error",
            processingError="ocr_engine_error",
        )


def without_a_final_pass(result, recipe):
    """What the package answers: a pass only when its recipe says that passes are not suspended. The readings of each
    place, a reject and a failure stay as they are."""
    if result["verdict"] == "OK" and recipe.get("suspendOK") is not False:
        return dict(result, verdict="REVIEW", reason="automatic_pass_not_offered")
    return result


if __name__ == "__main__":
    import sys

    root = Path(__file__).resolve().parent
    recipe = json.loads((root / "recipe.json").read_text(encoding="utf-8"))
    if recipe.get("digest"):
        recipe["tuned"] = str(root / "tuned.onnx")
    print(
        json.dumps(
            without_a_final_pass(
                predict(Path(sys.argv[1]).read_bytes(), recipe, root, recipe["provider"]), recipe),
            ensure_ascii=False,
        )
    )
