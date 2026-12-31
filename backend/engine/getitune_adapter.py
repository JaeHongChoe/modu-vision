"""Bridge the owned backend worker to a separate GetiTune interpreter."""
import hashlib
import json
import os
from pathlib import Path
from statistics import median
import subprocess
import sys
import threading
from contextlib import ExitStack

from backend.engine.process_isolation import session_isolation
from backend.engine.training_rounds import FROM_NOTHING_EXIT, SWITCHED_OFF_EXIT, nothing_learned_exit
from backend.engine.runtime_deadline import _terminate_owned

from backend.engine import stay_offline, training_exit
from backend.engine.dataset_loaders import ClassificationDataset
from backend.engine.finished_model import require_learned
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


def apply_automatic_setting(recipe, plan):
    """Carry the measured one-button detection plan into the engine recipe (see dense_auto)."""
    recipe["automaticSetting"] = plan
    recipe["trainingBudgetSeconds"] = plan["trainingBudgetSeconds"]
    if plan.get("patience"):
        recipe["patience"] = plan["patience"]
    if plan["model"] != "yolox_tiny":
        recipe.update(model=plan["model"], pinWeights=True)
    if plan.get("tileSize"):
        from backend.engine.inspection_tiles import check_splits
        check_splits(recipe["rows"], recipe.get("snapshotDigests", {}))
        recipe.update(tileSize=plan["tileSize"], tileOverlap=plan["tileOverlap"], autoTile=True)


def detection_input_size(train, device):
    return detection_input_policy(train, device)["inputSize"]


def _frozen_state(folder):
    """The project's state at the start, kept beside the photos of a classification training. None: another folder."""
    manifest = Path(folder).parent / "manifest.json"
    return json.loads(manifest.read_text(encoding="utf-8"))["state"] if manifest.is_file() else None


def in_draw_order(rows, state):
    """The rows of a classification training with each class of each split in the order of ``store.draw_order``.

    The folder is read by file name. A training draws its batches and folds from the place of a row, so the same photos
    under other names would give another model. What they hold orders them instead (R795)."""
    from backend.api.v2 import store
    known = {f"{store.photo_folder(photo)}/{photo['file']}": photo.get("sha256")
             for photo in (state or {}).get("photos", {}).values() if photo.get("label")}
    photos = {}
    for path, *_ in rows:
        file = Path(path)
        digest = known.get(f"{file.parent.name}/{file.name}") or store.sha256_file(file)
        photos[path] = dict(sha256=digest, file=file.name)
    place = {path: n for n, path in enumerate(store.draw_order(photos))}
    part = {}   # the splits and the classes keep the order in which the folder gives them
    for _, label, split in rows:
        part.setdefault((split, label), len(part))
    return sorted(rows, key=lambda row: (part[row[2], row[1]], place[row[0]]))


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
        from backend.engine.segmentation_geometry import measure, read_samples
        samples = read_samples(spec["dataset_path"])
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
        held_out = []
        splits = ["train", "val"]
        if (source/"annotations_test.json").exists():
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
                # The fitting process reads ``rows`` only. The finished detector is measured on the test photos.
                (held_out if split == "test" and not patch else rows).append(
                    [str(path), boxes.get(image["id"], []), split, image["photoId"], image["originalName"]])
                if image.get("snapshotDigest"):
                    snapshot_digests[str(path)] = image["snapshotDigest"]
        if held_out:
            from backend.engine.inspection_tiles import check_splits
            check_splits(rows + held_out, snapshot_digests)
        recipe = dict(task="detection", input_size=options.get("input_size", 416), rows=rows, snapshotDigests=snapshot_digests, classes=classes, epochs=options["epochs"], batch=options["batch_size"],
                      pretrained=options["pretrained"], device=device, preset=spec["preset"],
                      **({"heldOutRows": held_out} if held_out else {}))
    else:
        rows = []
        splits = ("train", "val") if options.get("validation_only") and not patch else ("train", "val", "test")
        for split in splits:
            dataset = ClassificationDataset(spec["dataset_path"], split=split)
            for path, index in dataset.samples:
                rows.append([str(path), dataset.classes[index], split])
        classes = list(dataset.classes)
        rows = in_draw_order(rows, _frozen_state(spec["dataset_path"]))
        if patch and options["advanced"].get("synthesis") and len(classes)==1:
            classes.append(options["advanced"]["synthesis"].get("targetClass") or "결함")
        recipe = dict(rows=rows, classes=classes, normal_classes=options.get("normal_classes", []), epochs=options["epochs"], batch=options["batch_size"],
                      pretrained=options["pretrained"], device=device, preset=spec["preset"])
    advanced = options.get("advanced") or {}
    if options.get("dense_defaults"):
        recipe["denseDefaults"] = True
        if not advanced:
            photos = sum(row[2] == "train" for row in recipe["rows"])
            if spec["task"] == "segmentation":
                from backend.engine.dense_auto import segmentation_budget
                recipe["trainingBudgetSeconds"] = segmentation_budget(photos, device)
            else:
                recipe["trainingBudgetSeconds"] = dense_time_budget(photos, device)
    automatic = options.get("automatic_setting")
    if automatic and spec["task"] == "detection" and not advanced:
        apply_automatic_setting(recipe, automatic)
    native_obb = advanced.get("model") == "rfdetr_nano_obb"
    if native_obb or advanced.get("model") == "oriented_yolox_tiny":
        recipe["orientedLabels"] = oriented_labels
    if options.get("validation_only"):
        recipe["validation_only"] = True
    if advanced:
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
        if options.get("pretrained") and not recipe["pretrained"]:
            recipe["pretrainedSwitchedOff"] = True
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
        state = _frozen_state(spec["dataset_path"])
        if state:
            photos = state["photos"]
            # The trainer draws its folds over these names in their order: named by a picture, not by an id, which is
            # new with every upload (R795). One picture is never in two groups.
            lookup = {(photos[pid]["label"], photos[pid]["file"]): photos[ids[0]].get("sha256") or min(ids)
                      for ids in part_groups(photos, state) for pid in ids}
            recipe["groups"] = {p: lookup[(label, Path(p).name)] for p,label,_ in recipe["rows"]}
    model = advanced.get("model")
    if spec["task"] == "classification" and not (patch or frozen or model):
        model = recipe["model"] = options.get("backbone") or "efficientnet_b0"
    if options.get("requirePassEvidence"):
        recipe["requirePassEvidence"] = True
    if anomaly:
        recipe["anomalyPolicyVersion"] = 3
    if anomaly or frozen:
        recipe["targetReviewShare"] = options.get("targetReviewShare", .10)
    path = root / ("patchcore-input.json" if anomaly else "getitune-input.json")
    path.write_text(json.dumps(recipe, ensure_ascii=False), encoding="utf-8")
    scratch = (spec["task"] == "classification" and not (patch or frozen or anomaly)
               and recipe["normal_classes"] and nothing_learned_exit(recipe) in (FROM_NOTHING_EXIT, SWITCHED_OFF_EXIT))
    config = dict(epochs=recipe["epochs"], device=recipe["device"])
    callback.on_training_start(dict(config, scratchStart=1) if scratch else config)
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
    def start_engine():
        # Recheck after the start callback and any photo preparation, for each attempt.
        if recipe["pretrained"] and model in ("efficientnet_b0", "efficientnet_b3"):
            from backend.api.v2 import training_options
            try:
                present = training_options.available(model)
            except OSError:  # removed between is_file() and stat()
                present = False
            if not present:
                raise RuntimeError(f"‘{training_options.DISPLAY_NAMES[model]}’ " + stay_offline.SENTENCE)
        return _run_engine(command, environment, callback, cancelled, recipe, model)

    with ExitStack() as stack:
        if options.get("enhancement"):
            from backend.engine.enhancement_training_input import materialize
            worker_path = materialize(stack, root, recipe, options, cancelled)
            if worker_path is None:
                return {"status": "aborted"}
            command[4] = str(worker_path)
        code = start_engine()
        if scratch and code in (FROM_NOTHING_EXIT, SWITCHED_OFF_EXIT):
            # No model was exported. Keep the exact materialized photos, even with enhancement.
            if cancelled.is_set() or (root / "local_cancel.json").exists():
                return {"status": "aborted"}
            first = advanced.get("seed", 472)
            recipe.update(firstSeed=first, advanced=dict(advanced, seed=(first + 1) % (2 ** 31)))
            path.write_text(json.dumps(recipe, ensure_ascii=False), encoding="utf-8")
            if options.get("enhancement"):
                worker = json.loads(worker_path.read_text(encoding="utf-8"))
                worker.update(firstSeed=first, advanced=recipe["advanced"])
                worker_path.write_text(json.dumps(worker, ensure_ascii=False), encoding="utf-8")
            callback.on_training_start(dict(config, scratchStart=2))
            if cancelled.is_set() or (root / "local_cancel.json").exists():
                return {"status": "aborted"}
            code = start_engine()
    if cancelled.is_set():
        return {"status": "aborted"}
    if code:
        raise RuntimeError(f"{options.get('engine', 'getitune')} 학습 엔진이 오류로 끝났습니다 (종료 코드 {code}). "
                           "자세한 내용은 학습 작업 폴더의 local_worker.log에 있습니다.")
    # The end of the training writes its origin into the model's settings. It is written before the evaluation, so that
    # the files that the evaluation names are the files the model keeps (``model_files.measuring``).
    from backend.engine.training_provenance import persist_model_binding
    persist_model_binding(root, spec.get("dataset_binding"))
    selection_only = options.get("validation_only", False)
    if patch:
        from backend.engine.model_files import measuring
        from backend.engine.patch_runtime import evaluate
        rows = [r for r in recipe["rows"] if r[2]=="val" or (not selection_only and r[2]=="test")]
        with measuring(root,"patch-results.json") as written:
            evidence = evaluate(root,recipe,rows,cancelled)
            if cancelled.is_set():
                return {"status":"aborted"}
            written(lambda: (root/"patch-results.json").write_text(json.dumps(evidence),encoding="utf-8"))
        require_learned(root, spec["task"], recipe, cancelled)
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
    require_learned(root, spec["task"], recipe, cancelled)
    return {"status": "aborted" if cancelled.is_set() else "completed"}


def _run_engine(command, environment, callback, cancelled, recipe, model):
    """One owned process. Close its pipes and join both observers before returning its exit code."""
    advanced = recipe.get("advanced") or {}
    with ExitStack() as stack:
        memory = training_exit.MemoryEvidence()
        process = stack.enter_context(subprocess.Popen(
            command, env=environment, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace", **session_isolation()))
        finished = threading.Event()

        def watch_cancel():
            while not finished.wait(.05):
                memory.sample()
                if cancelled.is_set():
                    _terminate_owned(process)
                    return

        def read_errors():
            # In one pipe with the marks below, a warning written between a mark and its line end breaks the mark.
            for line in process.stderr:
                memory.read(line)
                print(line, end="", file=sys.stderr, flush=True)

        watcher = threading.Thread(target=watch_cancel)
        watcher.start()
        errors = threading.Thread(target=read_errors)
        errors.start()
        synthesis_failure = unreadable = None
        try:
            for line in process.stdout:
                memory.read(line)
                if line.startswith("MODU_STEP "):
                    callback.on_step_end(*json.loads(line[10:]))
                elif advanced.get("synthesis") and line.startswith("MODU_SYNTHESIS_FAILURE "):
                    from backend.engine.synthetic_defects import SYNTHESIS_FAILURES
                    synthesis_failure = SYNTHESIS_FAILURES.get(line.partition(" ")[2].strip())
                elif line.startswith(stay_offline.MARK):
                    unreadable = True
                elif line.startswith("MODU_EPOCH "):
                    epoch_record(callback, line[11:], recipe["epochs"])
                else:
                    print(line, end="", flush=True)
            process.wait()
        finally:
            finished.set()
            watcher.join()
            if process.poll() is None:
                _terminate_owned(process)
            errors.join()
    if cancelled.is_set():
        return process.returncode
    if process.returncode and (failure := memory.failure(process.returncode)):
        raise RuntimeError(failure)
    if process.returncode == 1 and synthesis_failure:
        raise RuntimeError(synthesis_failure)
    if process.returncode == 1 and unreadable:
        from backend.api.v2.training_options import DISPLAY_NAMES
        name = DISPLAY_NAMES.get(model or recipe.get("model") or recipe.get("backbone"))
        raise RuntimeError((f"‘{name}’ " if name else "") + stay_offline.SENTENCE)
    return process.returncode


def epoch_record(callback, text, epochs):
    """Pass one finished epoch from an engine script (a MODU_EPOCH line) to the status callback.

    The line is JSON with epoch (1-based), epochs, trainLoss, optional valLoss and lr, and metrics (validation
    scores). A malformed line is ignored: the training goes on and the curve simply lacks that epoch."""
    try:
        row = json.loads(text)
        epoch = int(row["epoch"])
    except (ValueError, KeyError, TypeError):
        return
    if epoch < 1:
        return
    callback.on_epoch_end(epoch - 1, int(row.get("epochs") or epochs or 0), row.get("trainLoss"), row.get("valLoss"),
                          row.get("lr") or 0.0, row.get("metrics") if isinstance(row.get("metrics"), dict) else {})


def anomaly_evidence(root, source, rows, cancelled, filename="anomaly-results.json"):
    from backend.engine.model_files import measuring
    with measuring(root, filename) as written:
        evidence = _anomaly_rows(root, source, rows, cancelled)
        if evidence is not None:
            written(lambda: (root/filename).write_text(json.dumps(evidence),encoding="utf-8"))


def _anomaly_rows(root, source, rows, cancelled):
    from backend.api.v2.model_manifests import prove_inputs
    from backend.engine.patchcore_runtime import evaluate
    import numpy as np
    given = [(str(source/row["file"]), row) for row in rows if row["split"] != "train"]
    prove_inputs(root.name, "anomaly", [(path, row["photoId"], row["name"]) for path, row in given],
                 {path: row["sha256"] for path, row in given if row.get("sha256")})
    evidence = []
    for row in rows:
        if cancelled.is_set():
            return None
        if row["split"] == "train":
            continue
        item = {k:row[k] for k in ("photoId","name","label","split","groupKey","partId")}
        try:
            scores, peaks = evaluate(root,source/row["file"],row["shapes"])
            item.update(score=float(scores.max()),polygons=peaks)
            target = root/(row["photoId"]+".scores.npy")
            np.save(target,scores,allow_pickle=False)
            item["scoresDigest"] = hashlib.sha256(target.read_bytes()).hexdigest()
        except Exception as exc:
            item.update(score=None,polygons=[],error=type(exc).__name__)
        evidence.append(item)
    return evidence
