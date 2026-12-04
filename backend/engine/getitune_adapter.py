"""Bridge the owned backend worker to a separate GetiTune interpreter."""
import json
import os
from pathlib import Path
from statistics import median
import subprocess
import threading
from contextlib import ExitStack

from backend.engine.process_isolation import session_isolation
from backend.engine.runtime_deadline import _terminate_owned

from backend.engine.dataset_loaders import ClassificationDataset
from backend.engine.anomalib_recipes import RECIPES as ANOMALY_RECIPES


def detection_input_policy(train, device):
    """YOLOX loses boundary detail when boxes become smaller than its finest stride."""
    sizes = {image["id"]: max(image["width"], image["height"]) for image in train["images"]}
    short_edges = [416 * min(ann["bbox"][2:]) / sizes[ann["image_id"]] for ann in train["annotations"]]
    share = sum(edge < 4 for edge in short_edges) / len(short_edges) if short_edges else 0.0
    small = bool(sizes) and median(sizes.values()) >= 640 and share >= 0.04
    large = small and device.startswith("cuda")
    return dict(inputSize=640 if large else 416, shortSideBelow4At416Share=share,
                boxCount=len(short_edges),
                reason="small_boxes" if large else "cpu_default" if small else "default_geometry")


def dense_time_budget(photos, device):
    """Bound fitting at the first validation boundary after the allotted seconds."""
    return max(600, 6 * photos) if device.startswith("cuda") else max(900, 10 * photos)


def detection_input_size(train, device):
    return detection_input_policy(train, device)["inputSize"]


def train(spec, callback, cancelled):
    root = Path(spec["output_dir"])
    options = spec["config_overrides"]
    device = options.get("getitune_device", spec["device"])
    anomaly = options.get("engine") == "anomalib"
    patch = (options.get("advanced") or {}).get("model", "").startswith("patch_")
    if anomaly:
        source = Path(spec["dataset_path"]).resolve()
        rows = json.loads((source/"photos.json").read_text(encoding="utf-8"))
        for row in rows:
            if not str(row["photoId"]).removeprefix("p_").isalnum() or not (source/row["file"]).resolve().is_relative_to(source):
                raise ValueError("Invalid snapshot path")
        paths = [str(source/r["file"]) for r in rows if r["split"] == "train" and r["label"] == "good"]
        recipe = dict(paths=paths,tileSize=256,overlap=32,merge="max",epochs=1,device=device,
                      pretrained=True,backbone="resnet18.a1_in1k", autoBackbone=not options.get("advanced"))
    elif spec["task"] == "segmentation":
        from backend.engine.segmentation_geometry import measure
        samples = json.loads((Path(spec["dataset_path"])/"samples.json").read_text(encoding="utf-8"))
        advanced = options.get("advanced") or {}
        if patch:
            geometry = {}
        elif advanced.get("synthesis"):
            size = advanced.get("inputSize", 256)
            geometry = dict(input_size=size,tileSize=size,shortEdgeP10At256=None,shortEdgeP10At512=None)
        else:
            geometry = measure(samples["rows"])
            if options.get("dense_defaults") and geometry["tileSize"] and device.startswith("cuda"):
                geometry.update(tileSize=256, tileOverlap=64, autoTile=True)
        recipe = dict(task="segmentation", **samples, **geometry, epochs=options["epochs"],
                      batch=options["batch_size"], pretrained=options.get("pretrained", False), device=device,preset=spec["preset"])
    elif spec["task"] == "detection":
        source = Path(spec["dataset_path"])
        rows = []
        oriented_labels = {}
        snapshot_digests = {}
        splits = ["train", "val"]
        if patch and (source/"annotations_test.json").exists():
            splits.append("test")
        for split in splits:
            data = json.loads((source / f"annotations_{split}.json").read_text(encoding='utf-8'))
            classes = [c["name"] for c in data["categories"]]
            rotated = {}
            boxes = {}
            for ann in data["annotations"]:
                if ann.get("rotated"):
                    rotated.setdefault(ann["image_id"], []).append({k: ann[k] for k in ("bbox","rotated","category_id")})
                x, y, w, h = ann["bbox"]
                boxes.setdefault(ann["image_id"], []).append([x, y, x+w, y+h, ann["category_id"]-1])
            for image in data["images"]:
                path = source / "images" / split / image["file_name"]
                oriented_labels[str(path)] = rotated.get(image["id"], [])
                rows.append([str(path), boxes.get(image["id"], []), split, image["photoId"], image["originalName"]])
                if image.get("snapshotDigest"):
                    snapshot_digests[str(path)] = image["snapshotDigest"]
        recipe = dict(task="detection", input_size=options.get("input_size", 416), rows=rows, snapshotDigests=snapshot_digests, classes=classes, epochs=options["epochs"], batch=options["batch_size"],
                      pretrained=options["pretrained"], device=device, preset=spec["preset"])
    else:
        rows = []
        splits = ("train", "val") if options.get("validation_only") and not patch else ("train", "val", "test")
        for split in splits:
            dataset = ClassificationDataset(spec["dataset_path"], split=split)
            for path, index in dataset.samples:
                rows.append([str(path), dataset.classes[index], split])
        classes = list(dataset.classes)
        if patch and options["advanced"].get("synthesis") and len(classes)==1:
            classes.append(options["advanced"]["synthesis"].get("targetClass") or "결함")
        recipe = dict(rows=rows, classes=classes, normal_classes=options.get("normal_classes", []), epochs=options["epochs"], batch=options["batch_size"],
                      pretrained=options["pretrained"], device=device, preset=spec["preset"])
    advanced = options.get("advanced") or {}
    if options.get("dense_defaults"):
        recipe["denseDefaults"] = True
        if not advanced:
            photos = sum(row[2] == "train" for row in recipe["rows"])
            recipe["trainingBudgetSeconds"] = dense_time_budget(photos, device)
    native_obb = advanced.get("model") == "rfdetr_nano_obb"
    if native_obb or advanced.get("model") == "oriented_yolox_tiny":
        recipe["orientedLabels"] = oriented_labels
    if advanced:
        recipe["validation_only"] = options.get("validation_only", False)
        recipe["advanced"] = advanced
        if anomaly:
            if "inputMode" in advanced:
                recipe["inputMode"] = advanced["inputMode"]
            selected = ANOMALY_RECIPES.get(advanced["model"])
            if selected:
                recipe.update(anomalyMethod=selected.method, backbone=selected.backbone,
                              weightSource=selected.weight_source, epochs=selected.epochs)
            else:
                recipe["backbone"] = advanced["model"]
        if "inputSize" in advanced:
            recipe["tileSize" if anomaly else "input_size"] = advanced["inputSize"]
        if "tileSize" in advanced:
            recipe["tileSize"] = advanced["tileSize"]
        if not patch and recipe.get("tileSize") and (spec["task"] == "detection" or "tileOverlap" in advanced):
            from backend.engine.inspection_tiles import check_splits
            check_splits(recipe["rows"], recipe.get("snapshotDigests", {}))
            recipe["tileOverlap"] = advanced.get("tileOverlap", recipe["tileSize"] // 4)
        for option, key in (("epochs", "epochs"), ("batchSize", "batch"), ("pretrained", "pretrained")):
            if option in advanced:
                recipe[key] = advanced[option]
    if spec["task"] == "detection" and options.get("input_size_policy"):
        policy = options["input_size_policy"]
        recipe["inputSizePolicy"] = (
            {**policy, "inputSize": recipe["input_size"], "reason": "explicit"}
            if "inputSize" in advanced else policy
        )
    if patch:
        recipe.update(task=spec["task"], pretrained=True)
    if options.get("pretrained_weights") is not None:
        recipe["pretrainedWeights"] = options["pretrained_weights"]
    frozen = options.get("frozen_backbone")
    if frozen:
        recipe["frozenBackbone"] = frozen
        recipe["missRateTarget"] = options.get("missRateTarget", .05)
        from backend.api.v2.anomaly import part_groups
        manifest = Path(spec["dataset_path"]).parent / "manifest.json"
        if manifest.is_file():
            photos = json.loads(manifest.read_text(encoding="utf-8"))["state"]["photos"]
            lookup = {(photos[pid]["label"], photos[pid]["file"]): min(ids)
                      for ids in part_groups(photos) for pid in ids}
            recipe["groups"] = {p: lookup[(label, Path(p).name)] for p,label,_ in recipe["rows"]}
    if options.get("requirePassEvidence"):
        recipe["requirePassEvidence"] = True
    if anomaly:
        recipe["anomalyPolicyVersion"] = 3
    if anomaly or frozen:
        recipe["targetReviewShare"] = options.get("targetReviewShare", .10)
    path = root / ("patchcore-input.json" if anomaly else "getitune-input.json")
    path.write_text(json.dumps(recipe, ensure_ascii=False), encoding="utf-8")
    callback.on_training_start(dict(epochs=recipe["epochs"], device=recipe["device"]))
    variable = "MODU_ANOMALY_PYTHON" if anomaly or patch or frozen else "MODU_GETITUNE_PYTHON"
    script = Path(__file__).with_name("patch_classifier_fit.py" if patch else "patchcore_fit.py" if anomaly else "getitune_fit.py")
    if frozen:
        script = Path(__file__).with_name("frozen_classifier_fit.py")
    if recipe.get("anomalyMethod"):
        script = Path(__file__).with_name("anomalib_fit.py")
    if native_obb:
        variable = "MODU_RFDETR_OBB_PYTHON"
        script = Path(__file__).with_name("rfdetr_fit.py")
    command = [os.environ[variable], "-I", "-u", str(script), str(path), "--owned"]
    environment = os.environ.copy()
    if recipe["pretrained"]:
        data_dir = Path(environment.get("VISION_AI_STUDIO_USER_DATA_DIR") or Path.home() / ".modu_vision")
        environment.setdefault("PRETRAINED_WEIGHTS_CACHE_DIR", str(data_dir / "getitune-weights"))
    if recipe["device"].startswith("cuda"):
        # A reservation names a logical index in the backend's visibility mask.
        index = int(recipe["device"].partition(":")[2] or 0)
        visible = environment.get("CUDA_VISIBLE_DEVICES")
        environment["CUDA_VISIBLE_DEVICES"] = options.get("scheduled_gpu_uuid") or (visible.split(",")[index] if visible else str(index))
        environment["MODU_TRAINING_JOB"] = root.name
    with ExitStack() as stack:
        if options.get("enhancement"):
            from backend.engine.enhancement_training_input import materialize
            worker_path = materialize(stack, root, recipe, options, cancelled)
            if worker_path is None:
                return {"status": "aborted"}
            command[4] = str(worker_path)
        process = stack.enter_context(subprocess.Popen(
            command, env=environment, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace", **session_isolation()))
        finished = threading.Event()

        def watch_cancel():
            while not finished.wait(.05):
                if cancelled.is_set():
                    _terminate_owned(process)
                    return

        watcher = threading.Thread(target=watch_cancel)
        watcher.start()
        try:
            for line in process.stdout:
                if line.startswith("MODU_STEP "):
                    callback.on_step_end(*json.loads(line[10:]))
                else:
                    print(line, end="", flush=True)
            process.wait()
        finally:
            finished.set()
            watcher.join()
            if process.poll() is None:
                _terminate_owned(process)
    if cancelled.is_set():
        return {"status": "aborted"}
    if process.returncode:
        raise RuntimeError(f"{options.get('engine', 'getitune')} 학습 실패 (종료 코드 {process.returncode}). local_worker.log를 확인하세요.")
    selection_only = options.get("validation_only", False)
    if patch:
        from backend.engine.patch_runtime import evaluate
        rows = [r for r in recipe["rows"] if r[2]=="val" or (not selection_only and r[2]=="test")]
        evidence = evaluate(root,recipe,rows,cancelled)
        if cancelled.is_set():
            return {"status":"aborted"}
        (root/"patch-results.json").write_text(json.dumps(evidence),encoding="utf-8")
        return {"status":"completed"}
    if anomaly:
        if selection_only:
            (root / "test-source.json").write_text(json.dumps(str(source)), encoding="utf-8")
        anomaly_evidence(root, source, [r for r in rows if not selection_only or r["split"] == "val"], cancelled,
                         "validation-only.json" if selection_only else "anomaly-results.json")
    if spec["task"] == "segmentation":
        from backend.engine.segmentation_runtime import evaluate
        evaluate(root, recipe, cancelled, validation_only=selection_only)
    if spec["task"] == "classification":
        from backend.engine.getitune_runtime import Classifier
        Classifier(root).save_validation_scores(recipe["rows"])
    return {"status": "completed"}


def anomaly_evidence(root, source, rows, cancelled, filename="anomaly-results.json"):
    from backend.engine.patchcore_runtime import evaluate
    import numpy as np
    evidence = []
    for row in rows:
        if cancelled.is_set():
            return
        if row["split"] == "train":
            continue
        item = {k:row[k] for k in ("photoId","name","label","split","groupKey","partId")}
        try:
            scores, peaks = evaluate(root,source/row["file"],row["shapes"])
            item.update(score=float(scores.max()),polygons=peaks)
            np.save(root/(row["photoId"]+".scores.npy"),scores,allow_pickle=False)
        except Exception as exc:
            item.update(score=None,polygons=[],error=type(exc).__name__)
        evidence.append(item)
    (root/filename).write_text(json.dumps(evidence),encoding="utf-8")
