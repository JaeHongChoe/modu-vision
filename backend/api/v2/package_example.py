"""Run python predict.py photo.jpg in the extracted package.

Optional accelerated runtime (see README.txt): python predict.py --check openvino <folder of photos> compares every
photo on the CPU and on the accelerated runtime and records a pass only when no verdict became more lenient and no
defect score moved toward a pass beyond the tolerance; python predict.py --runtime openvino photo.jpg then uses it,
and falls back to the CPU whenever that record does not match this graph, criterion and runtime. A verdict of another
runtime than the CPU is no verdict on the part, whatever the model: it says so itself (trial, trialNotice).
"""

import hashlib
import json
import math
from pathlib import Path
import platform
import sys

import onnxruntime as ort
from PIL import Image, ImageOps
from portable import classify, detect
from photo_format import representation_error
from patchcore_tiles import score_map


RUNTIMES = {
    "openvino": ("OpenVINOExecutionProvider", {"device_type": "CPU", "precision": "FP32"}),
    "tensorrt": ("TensorrtExecutionProvider", {"trt_fp16_enable": False, "trt_int8_enable": False}),
}
CHECK = "runtime-check.json"
NOT_OPERATING = "비운영 검사 · 현장 판정 아님"
MEASUREMENT = "비교 측정 기록 · 현장 판정 아님"
SEVERITY = {"NG": 2, "REVIEW": 1, "OK": 0}
PHOTOS = (".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp")
MIN_PHOTOS = 10
TOLERANCE = 0.001
_providers = ["CPUExecutionProvider"]


def _session(path):
    """The main graph on the selected runtime; refuses a session that silently fell back to another provider."""
    session = ort.InferenceSession(str(path), providers=_providers)
    wanted = _providers[0] if isinstance(_providers[0], str) else _providers[0][0]
    if session.get_providers()[0] != wanted:
        raise RuntimeError("runtime_not_used")
    return session


def predict(photo, crop_path=None, runtime=None):
    root = Path(__file__).resolve().parent
    meta = json.loads((root / "metadata.json").read_text(encoding="utf-8"))
    if runtime:
        return _accelerated(photo, crop_path, meta, root, runtime)
    return _inspect(photo, crop_path, meta, root)


def _inspect(photo, crop_path, meta, root):
    """Use the same input, region rules and output on every runtime, including local checks."""
    spec = meta.get("enhancement")
    region = meta.get("inspectionRegion")
    hidden, suspended = False, meta.get("policy", {}).get("suspendOK")
    try:
        if region:
            from region_geometry import has_mask
            hidden = has_mask(region)
            photo = _masked(photo, region)
        if hidden:
            # Ask what would pass; none of it does (below).
            meta = dict(meta, policy=dict(meta["policy"], suspendOK=False))
        result = photo if isinstance(photo, dict) else _predict(photo, crop_path, meta, root)
        scores = result.pop("_scores", None)
        if scores is not None:
            from region_geometry import anomaly_regions
            result["regions"] = anomaly_regions(scores, result["threshold"])
        if region:
            from region_geometry import apply
            apply(result, region, revision=region.get("revision"))
        if hidden and (result.get("verdict") == "OK" or result.get("verdictAtThreshold") == "OK"):
            # As on the server: no automatic pass while something is hidden from the model, whatever the policy says.
            result["inspectionRegion"]["heldVerdict"] = "REVIEW" if suspended else result["verdict"]
            result.update(verdict="REVIEW", reason="inspection_region_hidden")
    except Exception:
        if not spec:
            raise
        result = dict(verdict="REVIEW", reason="enhancement_failed")
    if spec:
        result["enhancement"] = spec
        if result.get("reason") in (None, "inspection_region_hidden") and spec["method"] in ("realesrnet", "restoration"):
            result.update(verdict="REVIEW", reason="learned_enhancement_requires_review")
    if result.get("verdict") == "NG" and meta.get("policy", {}).get("automaticRejectHeld"):
        result.update(verdict="REVIEW", reason="reject_suspended")
    return _not_operating(result, meta["trialNotice"]) if meta.get("trial") else result


def _not_operating(result, notice):
    result.update(trial=True, trialNotice=notice)
    if result.get("verdict") == "OK":
        result.update(verdict="REVIEW", reason="trial_run")
    return result


def _non_original(image):
    """Match the server's original_input.require_original before a mask can erase PNG metadata."""
    if image.info.get("modu.enhanced"):
        return dict(verdict="REVIEW", reason="derived_image")
    if image.info.get("modu.synthetic"):
        return dict(verdict="REVIEW", reason="synthetic")
    if reason := representation_error(image):
        return dict(verdict="REVIEW", reason=reason)
    return None


def _masked(photo, region):
    """The inspection region of metadata.json: masked areas painted grey, as on the server."""
    import io
    from region_geometry import masked_bytes

    data = Path(photo).read_bytes()
    try:
        with Image.open(io.BytesIO(data)) as opened:
            if refused := _non_original(opened):
                return refused
        return io.BytesIO(masked_bytes(data, region))
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return dict(verdict="REVIEW", reason="unreadable")


def _placed(meta, width, height, threshold, **extra):
    """Where findings were measured, for the inspection region rule. Nothing without a region."""
    return dict(width=width, height=height, threshold=threshold, **extra) if meta.get("inspectionRegion") else {}


def _predict(photo, crop_path, meta, root):
    policy = meta["policy"]
    threshold = None if meta["task"] == "image_enhancement" else policy["threshold"]
    try:
        with Image.open(photo) as opened:
            if refused := _non_original(opened):
                return refused
            # The tile readers must see the source at native resolution, not a converted copy.
            if meta.get("engine") != "patch" and meta["task"] != "anomaly":
                image = ImageOps.exif_transpose(opened).convert("RGB")
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return dict(verdict="REVIEW", reason="unreadable")
    session = _session(root / "model.onnx")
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
        shape = _placed(meta, scores.shape[1], scores.shape[0], threshold, _scores=scores)
        decision = (
            "NG" if score >= threshold else "REVIEW" if policy["suspendOK"] else "OK"
        )
        if policy.get("policyVersion") in (2, 3):
            fail = policy["failThreshold"]
            decision = "NG" if fail is not None and score >= fail else "OK" if score < threshold and not policy["suspendOK"] else "REVIEW"
        return dict(score=score, verdict=decision, **shape)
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
                    from PIL import PngImagePlugin
                    from enhancement_portable import mark_derived
                    info = PngImagePlugin.PngInfo()
                    info.add_text("modu.enhanced", "1")
                    image = mark_derived(image)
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
        return dict(regions=regions, verdict=decision, **_placed(meta, mask.shape[1], mask.shape[0], threshold))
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
        return dict(boxes=boxes, verdict=decision, **_placed(meta, image.width, image.height, threshold), **extra)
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


def _fingerprint(root, runtime):
    def digest(name):
        return hashlib.sha256((root / name).read_bytes()).hexdigest()
    return dict(runtime=runtime, graph=digest("model.onnx"), metadata=digest("metadata.json"),
                onnxruntime=ort.__version__, providers=ort.get_available_providers(),
                machine=platform.machine(), processor=platform.processor())


def _refusal(meta, root, runtime):
    if runtime not in RUNTIMES:
        return "unknown_runtime"
    if meta.get("enhancement") or meta["task"] not in ("classification", "detection", "segmentation", "anomaly"):
        return "unsupported_task"
    if RUNTIMES[runtime][0] not in ort.get_available_providers():
        return "not_installed"
    try:
        record = json.loads((root / CHECK).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "not_checked"
    if record.get("state") != "passed" or record.get("fingerprint") != _fingerprint(root, runtime):
        return "check_outdated"
    return None


def _accelerated(photo, crop_path, meta, root, runtime):
    """Accelerated only with a matching passed local check; otherwise, or on any failure, the CPU result."""
    global _providers
    reason = _refusal(meta, root, runtime)
    if reason is None:
        _providers = [RUNTIMES[runtime]]
        try:
            return dict(_not_operating(_inspect(photo, crop_path, meta, root), NOT_OPERATING), runtime=runtime)
        except Exception:
            reason = "run_failed"
        finally:
            _providers = ["CPUExecutionProvider"]
    return dict(_inspect(photo, crop_path, meta, root), runtime="cpu", runtimeFallback=reason)


def _defect_score(result, normal):
    if result.get("score") is not None:
        return result["score"]
    if "boxes" in result or "regions" in result:
        return max((item["confidence"] for item in result.get("boxes") or result.get("regions") or []), default=0.0)
    if "prediction" in result:
        return 1 - result["confidence"] if result["prediction"] in normal else result["confidence"]
    return None


def _comparable(result, normal):
    if not result or result.get("reason") in ("unreadable", "processing_failed", "derived_image", "synthetic",
                                              "unsupported_depth", "multiple_frames", "enhancement_failed"):
        return False
    score = _defect_score(result, normal)
    return score is not None and math.isfinite(score)


def check(runtime, folder):
    """Compare every photo of the folder on the CPU and on the runtime; record a pass only without a lenient change."""
    global _providers
    root = Path(__file__).resolve().parent
    meta = json.loads((root / "metadata.json").read_text(encoding="utf-8"))
    (root / CHECK).unlink(missing_ok=True)
    photos = sorted(p for p in Path(folder).iterdir() if p.suffix.lower() in PHOTOS)
    policy, normal = meta["policy"], set(meta["policy"].get("normal") or [])
    threshold = abs(policy.get("threshold") or 0)
    counts = dict(compared=0, same=0, stricter=0, lenient=0, scoreShiftExceeded=0, referenceFailed=0, acceleratedFailed=0)
    lenient, reasons = [], []
    reason = _refusal(meta, root, runtime)
    if reason not in (None, "not_checked", "check_outdated"):
        reasons.append(reason)
    elif len(photos) < MIN_PHOTOS:
        reasons.append("too_few_photos")
    for photo in photos if not reasons else []:
        try:
            reference = _inspect(photo, None, meta, root)
        except Exception:
            reference = None
        if not _comparable(reference, normal):
            counts["referenceFailed"] += 1
            continue
        _providers = [RUNTIMES[runtime]]
        try:
            accelerated = _inspect(photo, None, meta, root)
        except Exception:
            accelerated = None
        finally:
            _providers = ["CPUExecutionProvider"]
        if not _comparable(accelerated, normal):
            counts["acceleratedFailed"] += 1
            continue
        counts["compared"] += 1
        before, after = (SEVERITY.get((r.get("inspectionRegion") or {}).get("heldVerdict") or r.get("verdict"), 1)
                         for r in (reference, accelerated))  # Without the hold of a hidden area, which both get.
        ref_score, acc_score = _defect_score(reference, normal), _defect_score(accelerated, normal)
        if after < before or (reference.get("verdict") is None and reference.get("prediction") != accelerated.get(
                "prediction")):
            counts["lenient"] += 1
            lenient.append(photo.name)
        elif ref_score is not None and acc_score is not None and ref_score - acc_score > TOLERANCE * max(
                1.0, abs(ref_score), threshold):
            counts["scoreShiftExceeded"] += 1
            lenient.append(photo.name)
        elif after > before:
            counts["stricter"] += 1
        else:
            counts["same"] += 1
    for key, code in (("lenient", "lenient_verdict"), ("scoreShiftExceeded", "score_shift"),
                      ("referenceFailed", "reference_failed"), ("acceleratedFailed", "accelerated_failed")):
        if counts[key]:
            reasons.append(code)
    state = "refused" if reasons else "passed"
    report = dict(notice=MEASUREMENT, state=state, runtime=runtime, reasons=reasons, counts=counts, tolerance=TOLERANCE,
                  lenientPhotos=lenient[:30])
    if state == "passed":
        report["fingerprint"] = _fingerprint(root, runtime)
        temporary = root / (CHECK + ".tmp")
        temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(root / CHECK)
    return report


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["--check"] and len(args) == 3:
        report = check(args[1], args[2])
        print(json.dumps({k: v for k, v in report.items() if k != "fingerprint"}, ensure_ascii=False))
        sys.exit(0 if report["state"] == "passed" else 1)
    runtime = None
    if args[:1] == ["--runtime"] and len(args) >= 3:
        runtime, args = args[1], args[2:]
    print(json.dumps(predict(*args, runtime=runtime), ensure_ascii=False))
