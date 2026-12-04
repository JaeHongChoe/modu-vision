"""Run python predict.py photo.jpg in the extracted package."""

import json
from pathlib import Path
import sys

import onnxruntime as ort
from PIL import Image, ImageOps
from portable import classify, detect
from patchcore_tiles import score_map


def predict(photo, crop_path=None):
    root = Path(__file__).resolve().parent
    meta = json.loads((root / "metadata.json").read_text(encoding="utf-8"))
    spec = meta.get("enhancement")
    try:
        result = _predict(photo, crop_path, meta, root)
    except Exception:
        if not spec:
            raise
        result = dict(verdict="REVIEW", reason="enhancement_failed")
    if spec:
        result["enhancement"] = spec
        if "reason" not in result and spec["method"] in ("realesrnet", "restoration"):
            result.update(verdict="REVIEW", reason="learned_enhancement_requires_review")
    return result


def _predict(photo, crop_path, meta, root):
    policy = meta["policy"]
    threshold = policy["threshold"]
    session = ort.InferenceSession(
        str(root / "model.onnx"), providers=["CPUExecutionProvider"]
    )
    if meta.get("engine")=="patch":
        from patch_inspection import inspect
        return inspect(photo,meta,lambda x:session.run(None,{"tiles":x})[0])
    if meta["task"] == "anomaly":
        try:
            scores = score_map(
                photo,
                meta,
                lambda x: session.run(None, {session.get_inputs()[0].name: x})[0],
            )
        except (OSError, ValueError, RuntimeError):
            return dict(score=None, verdict="REVIEW", reason="processing_failed")
        score = float(scores.max())
        decision = (
            "NG" if score >= threshold else "REVIEW" if policy["suspendOK"] else "OK"
        )
        if policy.get("policyVersion") in (2, 3):
            fail = policy["failThreshold"]
            decision = "NG" if fail is not None and score >= fail else "OK" if score < threshold and not policy["suspendOK"] else "REVIEW"
        return dict(score=score, verdict=decision)
    try:
        with Image.open(photo) as opened:
            if opened.info.get("modu.enhanced"):
                return dict(verdict="REVIEW", reason="derived_image")
            image = ImageOps.exif_transpose(opened).convert("RGB")
    except (OSError, ValueError, Image.DecompressionBombError):
        return dict(verdict="REVIEW", reason="unreadable")
    if spec := meta.get("enhancement"):
        import hashlib
        from enhancement_portable import apply

        try:
            graph = root / ("model.onnx" if meta["task"] == "image_enhancement" else "enhancement.onnx")
            model = None
            if spec["method"] in ("realesrnet", "restoration"):
                with graph.open("rb") as stream:
                    if hashlib.file_digest(stream, "sha256").hexdigest() != spec.get("graphSha256"):
                        raise ValueError("화질 개선 모델 SHA-256 불일치")
                model = session if meta["task"] == "image_enhancement" else ort.InferenceSession(
                    str(graph), providers=["CPUExecutionProvider"])
            image = Image.fromarray(apply(image, spec, model))
            if meta["task"] == "image_enhancement":
                if crop_path:
                    from PIL import ImageDraw, PngImagePlugin
                    info = PngImagePlugin.PngInfo()
                    info.add_text("modu.enhanced", "1")
                    draw = ImageDraw.Draw(image)
                    draw.rectangle((0, 0, image.width, 17), fill="black")
                    draw.text((3, 2), "ENHANCED / DERIVED", fill="white")
                    # Exclusive creation rejects aliases, symlinks and existing originals.
                    with Path(crop_path).open("xb") as file:
                        image.save(file, "PNG", pnginfo=info)
                return dict(derived=True, original=str(photo), enhanced=str(crop_path) if crop_path else None,
                            verdict="REVIEW", reason="derived_image")
        except (OSError, ValueError, RuntimeError):
            return dict(verdict="REVIEW", reason="enhancement_failed")
    if meta["task"] == "segmentation":
        from segmentation_geometry import components, run_mask

        try:
            mask, confidence = run_mask(session, meta, image)
            _, regions = components(mask, meta["classes"], confidence, fingerprint=True)
        except (OSError, ValueError, RuntimeError):
            return dict(verdict="REVIEW", reason="processing_failed")
        score = max((r["confidence"] for r in regions), default=0.0)
        floor = min(threshold, max(0.3, threshold - 0.2))
        decision = ("NG" if regions and score >= threshold else
                    "REVIEW" if (regions and score >= floor) or policy["suspendOK"] else "OK")
        return dict(regions=regions, verdict=decision)
    if meta["task"] == "detection":
        floor = min(threshold, max(0.3, threshold - 0.2))
        boxes, overflow = detect(session, meta, image, floor)
        if overflow is not None:
            decision = "REVIEW"
        elif boxes:
            decision = (
                "NG"
                if max(box["confidence"] for box in boxes) >= threshold
                else "REVIEW"
            )
        else:
            decision = "REVIEW" if policy["suspendOK"] else "OK"
        extra = {}
        if meta.get("family") == "oriented":
            from oriented_portable import alignment, aligned_crop, refine
            if meta.get("engine") != "rfdetr_obb" or meta.get("directionHead"):
                head = ort.InferenceSession(str(root/"orientation.onnx"), providers=["CPUExecutionProvider"])
                refine(image, boxes, head, direction_only=bool(meta.get("directionHead")))
            extra["alignment"] = alignment(boxes,threshold,overflow is not None)
            if policy.get("directionEnabled"):
                extra["upright"] = alignment(boxes,threshold,overflow is not None,directed=True)
            if crop_path and extra["alignment"]["verdict"] == "ALIGNED":
                aligned_crop(image, boxes[0]).save(crop_path,"PNG")
        return dict(boxes=boxes, verdict=decision, **extra)
    prediction, confidence = classify(session, meta, image)
    confidence = round(confidence, 4)
    normal = prediction in policy["normal"]
    decision = None
    if policy["normal"]:
        decision = "OK" if normal else "NG"
        if confidence < (threshold if normal else policy["defectThreshold"]) or (
            normal and policy["suspendOK"]
        ):
            decision = "REVIEW"
    return dict(prediction=prediction, confidence=confidence, verdict=decision)


if __name__ == "__main__":
    print(json.dumps(predict(*sys.argv[1:]), ensure_ascii=False))
