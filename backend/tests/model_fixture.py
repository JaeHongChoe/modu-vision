"""Files left by training, for tests that stand in for the training engine."""
import json

from backend.api.v2.enhancement_options import EnhancementRecipe


def description(kind, **values):
    if kind == "text_reading":
        return dict(task=kind, recipe="korean_PP-OCRv5_mobile_rec") | values
    if kind == "image_enhancement":
        spec = EnhancementRecipe(name="사진 쌍 복원", method="restoration", modelId="job_enhance_" + "0" * 32)
        return dict(task=kind, family=kind, recipe="restoration", enhancement=spec.resolved(), trainingOptions={}) | values
    if kind == "anomaly":
        return dict(paths=["good.png"], tileSize=256, overlap=32, anomalyPolicyVersion=3,
                    targetReviewShare=.1) | values

    recipes = dict(classification="efficientnet_b0", detection="yolox_tiny", segmentation="segnext_t",
                   frozen_classifier="frozen_resnet18", patch="patch_resnet18")
    recipe = values.get("recipe", recipes[kind])
    task = kind if kind in ("detection", "segmentation") else "classification"
    size = values.get("patchSize", 256)
    meta = dict(engine="getitune", recipe=recipe, task=task, device="cpu", classes=["NG", "OK"],
                input_size=[size, size], mean=[.485, .456, .406], std=[.229, .224, .225],
                pretrained=False, pretrained_source=None, trainingOptions=dict(model=recipe))
    if kind in ("frozen_classifier", "patch"):
        meta.update(engine=kind, pretrained=True, pretrained_source="https://huggingface.co/timm/resnet18.a1_in1k")
    if kind == "frozen_classifier":
        meta.update(passGate=dict(cutoff=None, normalClass=None), targetReviewShare=.1)
    elif kind == "patch":
        meta.update(patchSize=size, stride=size // 2, threshold=.5, normalClasses=["OK"])
    elif kind == "detection":
        meta.update(classes=["scratch"], pad=114, score_floor=.01, nms_iou=.5, confidence=.5)
    elif kind == "segmentation":
        meta.update(classes=["background", "scratch"], tileSize=None)
    return meta | values


def write_model(root, kind="classification", **values):
    """Preserve any graph supplied by the test, including graphs used for real inference."""
    root.mkdir(parents=True, exist_ok=True)
    meta = description(kind, **values)
    graph = dict(classification="classifier", frozen_classifier="classifier", patch="patch",
                 detection="detector", segmentation="segmenter", anomaly="patchcore", image_enhancement="enhancement")
    if kind != "text_reading":  # The OCR model is its recipe and uses the installed engine.
        path = root / (graph[kind] + ".onnx")
        if not path.exists():
            path.write_bytes(b"stand-in graph")
    name = "patchcore-input.json" if kind == "anomaly" else "model_meta.json"
    (root / name).write_text(json.dumps(meta), encoding="utf-8")
    return meta
