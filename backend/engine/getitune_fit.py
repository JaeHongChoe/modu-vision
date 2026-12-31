"""Entry point in the isolated engine environment. No backend dependencies."""
import json
import os
import threading
import time
import shutil
import sys
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

def stop_on_owner_exit():
    # The worker owns the only writer. EOF also arrives if that worker is killed
    # before it can reap this separate engine session.
    os.read(0, 1)
    os._exit(1)


if __name__ == "__main__" and "--owned" in sys.argv:
    threading.Thread(target=stop_on_owner_exit, daemon=True).start()

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import stay_offline
    stay_offline.install()


import torch
from datumaro.experimental import Dataset, Sample
from datumaro.experimental.categories import LabelCategories
from datumaro.experimental.export_import import export_dataset
from datumaro.experimental.fields import Subset, image_path_field, label_field, subset_field
from getitune.engine import create_engine
from getitune.types.export import ExportFormat
from lightning.pytorch import Callback, seed_everything


class Row(Sample):
    image: str = image_path_field()
    label: int = label_field()
    subset: Subset = subset_field()


YOLOX_PRIOR = 0.01
SCRATCH_PATIENCE_KEY = "model.init_args.scheduler.init_args.main_scheduler_callable.init_args.patience"


def initialize_yolox_priors(head):
    """Start class and objectness logits at a 1% prior, as the reference YOLOX head does.

    GetiTune 0.4's YOLOX head leaves these biases at 0, so a model trained without
    pretrained weights starts at score 0.25 on every one of its 8,400 anchors. On the
    one-photo positive control it never left that state: 0 of 7 objects, every anchor
    at the same score. A pretrained or warm-started model overwrites these biases.
    """
    import math

    prior = -math.log((1 - YOLOX_PRIOR) / YOLOX_PRIOR)
    for conv in [*head.multi_level_conv_cls, *head.multi_level_conv_obj]:
        torch.nn.init.constant_(conv.bias, prior)


def scratch_detection_settings(model, detection, recipe, advanced):
    """Keep the starting learning rate for YOLOX trained without pretrained or earlier weights.

    The recipe divides the rate by 10 whenever validation mAP stalls (GetiTune shortens the
    patience to 2 validations on small sets). A scratch model scores mAP 0 for its first
    epochs, so on the one-photo positive control the rate fell from 0.0002 to 2e-9 before
    the model found anything. Pretrained and warm-started runs keep the recipe schedule.
    """
    if model != "yolox_tiny" or not detection or recipe["pretrained"] or "warmStart" in advanced:
        return {}
    return {SCRATCH_PATIENCE_KEY: max(int(recipe["epochs"]), 1)}


def default_patience(detection, segmentation, recipe, advanced):
    """Rounds without improvement before a training stops when nobody chose a number; None keeps the engine's own.

    A detector that starts from nothing scores 0 for its first rounds, and the engine's 10 rounds ended it before it
    found anything (docs/rebuild/anomaly-job-2026-12-31.md). It runs all its rounds; the best one is kept as before.
    """
    if detection and not recipe["pretrained"] and "warmStart" not in advanced:
        return max(int(recipe["epochs"]), 1)
    return 15 if segmentation and recipe.get("denseDefaults") else recipe.get("patience")


SEGMENTATION_PRETRAINED_LR = 0.00006


def segmentation_learning_rate(recipe):
    """The publisher's SegNeXt rate for an approved pretrained backbone; 0.001 from scratch.

    At 0.001 the pretrained MSCAN-T stopped predicting any foreground on VisA (validation Dice 0 at every size);
    0.00006 was the chosen setting at 50, 100, 300 and 1,000 photos (docs/rebuild/detection-segmentation-quality.md).
    """
    return SEGMENTATION_PRETRAINED_LR if recipe.get("pretrained") else 0.001


def fit(path, work):
    from native_threads import allowed_threads
    root = path.parent
    cancel = root / "local_cancel.json"
    recipe = json.loads(path.read_text(encoding="utf-8"))
    classes = recipe["classes"]
    detection = recipe.get("task") == "detection"
    segmentation = recipe.get("task") == "segmentation"
    advanced = recipe.get("advanced", {})
    seed = advanced.get("seed", 472)
    model = advanced.get("model") or recipe.get("model") or ("segnext_t" if segmentation else "yolox_tiny" if detection else "efficientnet_b0")
    oriented = model == "oriented_yolox_tiny"
    if oriented:
        model = "yolox_tiny"
        recipe["pretrained"] = False
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from oriented_fit import fit_head
        fit_head(root, recipe)
    mean, std = [0.485, 0.456, 0.406], [0.229, 0.224, 0.225]
    if model == "yolox_s":
        mean, std = [0.0]*3, [1/255]*3
    if detection:
        import numpy as np
        import polars as pl
        from datumaro.experimental.fields import bbox_field

        class DetectionRow(Sample):
            image: str = image_path_field()
            bboxes: np.ndarray = bbox_field(pl.Float32())
            label: np.ndarray = label_field(pl.UInt16(), is_list=True)
            subset: Subset = subset_field()

    subsets = dict(train=Subset.TRAINING, val=Subset.VALIDATION, test=Subset.TESTING)
    if segmentation:
        # -I removes the script directory. Only add the trusted engine source directory.
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from segmentation_dataset import dataset as build_dataset
        dataset, train_count, weights = build_dataset(recipe, work, subsets)
    else:
        dataset = Dataset(DetectionRow if detection else Row, categories={"label": LabelCategories(labels=tuple(classes))})
        train_count = 0
        tiled = detection and recipe.get("tileSize")
        rows = recipe["rows"]
        if tiled:
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            from inspection_tiles import detection_rows
            rows = detection_rows(recipe, work)
        pending = []
        for image, label, split, *_ in rows:
            if split == "test" and (not detection or recipe.get("validation_only")):
                continue
            if detection:
                boxes = np.array(label, dtype=np.float32).reshape(-1, 5)
                sample = DetectionRow(image=image, bboxes=boxes[:, :4], label=boxes[:, 4].astype(np.uint16), subset=subsets[split])
                if tiled:
                    pending.append(sample)
                    if len(pending) == 128:
                        dataset.append_batch(pending)
                        pending.clear()
                else:
                    dataset.append(sample)
            else:
                dataset.append(Row(image=image, label=classes.index(label), subset=subsets[split]))
            train_count += split == "train"
        if pending:
            dataset.append_batch(pending)
    export_dataset(dataset, work / "dataset")
    batch = min(train_count, recipe["batch"])
    settings = {f"data.{split}_subset.{key}": value for split in subsets
                for key, value in {"batch_size": batch, "num_workers": 0}.items()}
    size = recipe.get("input_size", 416 if detection else 224)
    if detection or segmentation or "inputSize" in advanced:
        settings["data.input_size"] = [size, size]
    if segmentation:
        settings.update({"model.init_args.optimizer.init_args.lr": segmentation_learning_rate(recipe),
                         "model.init_args.scheduler.init_args.num_warmup_steps": 1,
                         "data.train_subset.augmentations_cpu": []})
    if model == "yolox_tiny" and recipe.get("denseDefaults"):
        settings["model.init_args.optimizer.init_args.lr"] = .001
    if "learningRate" in advanced:
        settings["model.init_args.optimizer.init_args.lr"] = advanced["learningRate"]
    settings.update(scratch_detection_settings(model, detection, recipe, advanced))
    if recipe.get("rarePhotoSampler"):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        settings["data.train_subset.sampler.class_path"] = "dense_sampling.RarePhotoSampler"
    if "augmentation" in advanced:
        transforms = []
        if advanced["augmentation"] != "none":
            strength = 0.1 if advanced["augmentation"] == "standard" else 0.25
            transforms.append(dict(class_path="kornia.augmentation.ColorJiggle",
                                   init_args=dict(brightness=strength, contrast=strength, p=0.5)))
        transforms.append(dict(class_path="kornia.augmentation.Normalize",
                               init_args=dict(mean=mean, std=std)))
        settings["data.train_subset.augmentations_gpu"] = transforms
        settings["data.train_subset.augmentations_cpu"] = ([] if segmentation else [
            dict(class_path="getitune.data.augmentation.transforms.Resize" if detection else "torchvision.transforms.v2.Resize",
                 init_args=dict(size=[size, size], **({"keep_aspect_ratio": True, "pad_value": 114} if detection else {})))])
    torch.set_num_threads(allowed_threads(4))
    seed_everything(seed, workers=True)
    initial_digest = None
    if (model in ("yolox_tiny", "segnext_t") or model == "yolox_s" and recipe.get("pinWeights")) and recipe["pretrained"]:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from training_recipes import PINNED_WEIGHTS, verified_dense_weights
        settings["model.init_args.pretrained_weights"] = str(
            verified_dense_weights(model, os.environ["PRETRAINED_WEIGHTS_CACHE_DIR"]))
        initial_digest = PINNED_WEIGHTS[model][1]
    engine = create_engine(model=model, task="SEMANTIC_SEGMENTATION" if segmentation else "DETECTION" if detection else "MULTI_CLASS_CLS", data=work / "dataset",
                           work_dir=work / "training", device="gpu" if recipe["device"].startswith("cuda") else "cpu",
                           **{"model.init_args.pretrained": str(recipe["pretrained"]).lower(), **settings})
    if list(engine.datamodule.label_info.label_names) != classes:
        raise ValueError("GetiTune class order differs from the project")
    if detection and model == "yolox_tiny" and not recipe["pretrained"]:
        initialize_yolox_priors(engine.model.model.bbox_head)

    observed = {}
    if "classWeights" in advanced:
        if set(classes) != set(advanced["classWeights"]):
            raise ValueError("클래스 가중치의 이름이 학습 클래스와 다릅니다.")
        weights = [advanced["classWeights"][name] for name in classes]
        if detection:
            class WeightedBCE(torch.nn.Module):
                def forward(self, logits, targets):
                    return torch.nn.functional.binary_cross_entropy_with_logits(
                        logits, targets, weight=logits.new_tensor(weights), reduction="sum")
            engine.model.model.criterion.loss_cls = WeightedBCE()
        elif not segmentation:
            engine.model.model.loss_module = torch.nn.CrossEntropyLoss(weight=torch.tensor(weights))
            engine.model.model.loss_module._non_persistent_buffers_set.add("weight")
    contract = dict(classes=classes, inputSize=size, model=model, tileSize=recipe.get("tileSize"), version=version("getitune"))
    if "tileOverlap" in recipe:
        contract["tileOverlap"] = recipe["tileOverlap"]
    if "enhancement" in recipe:
        contract["enhancement"] = recipe["enhancement"]
    if "warmStart" in advanced:
        from safetensors.torch import load_file
        import hashlib
        import re
        parent = advanced["warmStart"]
        if not re.fullmatch(r"job_[A-Za-z0-9][A-Za-z0-9_-]{0,119}", parent):
            raise ValueError("이전 모델 ID가 올바르지 않습니다.")
        folder = root.parent / parent
        weights_path = folder / "training.safetensors"
        if folder.is_symlink() or weights_path.is_symlink() or not weights_path.is_file():
            raise ValueError("이전 모델의 학습 가중치가 없습니다.")
        if json.loads((folder / "model_meta.json").read_text(encoding="utf-8")).get("trainingContract") != contract:
            raise ValueError("이전 모델의 클래스 순서, 레시피 또는 입력 계약이 다릅니다.")
        engine.model.load_state_dict(load_file(str(weights_path)), strict=True)
        observed["initialWeightsSha256"] = hashlib.sha256(weights_path.read_bytes()).hexdigest()
    if segmentation:
        class BalancedCE(torch.nn.Module):
            name = "loss_weighted_ce"
            def forward(self, logits, truth):
                if advanced.get("synthesis"):
                    # Online hard-negative mining on background pixels, including reviewed good tiles.
                    pixel_loss = torch.nn.functional.cross_entropy(logits, truth, weight=logits.new_tensor(weights), ignore_index=255, reduction="none")
                    background = pixel_loss[truth == 0]
                    positive = pixel_loss[(truth != 0) & (truth != 255)]
                    k = min(background.numel(), max(256, 3*positive.numel()))
                    return torch.cat([positive, background.topk(k).values]).mean()
                return torch.nn.functional.cross_entropy(logits, truth, weight=logits.new_tensor(weights), ignore_index=255)
        engine.model.model.criterion = BalancedCE()


    normal_ids = {classes.index(name) for name in recipe.get("normal_classes", []) if name in classes}
    recall_checkpoint = work / "defect-recall.ckpt"
    # -I removes the script directory. Only add the trusted engine source directory.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from training_rounds import kept_round, nothing_learned, nothing_learned_exit
    rounds = []

    class Progress(Callback):
        loss_sum = loss_batches = 0
        validated = None

        def on_train_epoch_start(self, trainer, pl_module):
            self.loss_sum, self.loss_batches, self.validated = 0.0, 0, None

        def on_validation_epoch_start(self, trainer, pl_module):
            self.misses = self.rejects = self.defects = self.goods = 0

        def on_validation_batch_end(self, trainer, pl_module, outputs, batch, batch_idx, dataloader_idx=0):
            if not normal_ids or trainer.sanity_checking:
                return
            for truth, predicted in zip(batch.labels, outputs.labels):
                good = int(truth) in normal_ids
                passed = int(predicted) in normal_ids
                self.defects += not good
                self.goods += good
                self.misses += not good and passed
                self.rejects += good and not passed

        def on_validation_epoch_end(self, trainer, pl_module):
            if trainer.sanity_checking:
                return
            # The epoch's validation scores for the training curve (validation photos only, never test photos).
            self.validated = {str(key): float(value) for key, value in trainer.callback_metrics.items()
                              if str(key).startswith("val/") and torch.is_tensor(value) and value.numel() == 1
                              and torch.isfinite(value)}
            if normal_ids:
                self.validated.update(missed=self.misses, rejected=self.rejects, defects=self.defects,
                                      goods=self.goods)
            budget = recipe.get("trainingBudgetSeconds")
            if budget and time.monotonic() - self.fit_started >= budget:
                trainer.should_stop = True
                observed["timeBudgetReached"] = True
            rounds.append(dict(epoch=trainer.current_epoch + 1, missed=self.misses, rejected=self.rejects,
                               defects=self.defects, goods=self.goods))
            if kept_round(rounds) is rounds[-1]:
                trainer.save_checkpoint(recall_checkpoint)
                observed["checkpoint_selection"] = dict(metric="defect_recall", **rounds[-1])

        def on_train_start(self, trainer, pl_module):
            self.fit_started = time.monotonic()
            device = pl_module.device
            observed["optimizerLearningRate"] = trainer.optimizers[0].param_groups[0]["lr"]
            observed["training_device"] = str(device)
            if recipe["device"].startswith("cuda"):
                if device.type != "cuda" or torch.cuda.device_count() != 1:
                    raise RuntimeError("GetiTune must train on exactly one visible CUDA device")
                observed["gpu_name"] = torch.cuda.get_device_name(device)
                observed["visible_gpu_count"] = torch.cuda.device_count()

        def on_train_epoch_end(self, trainer, pl_module):
            # One record per finished epoch: the mean training loss and that epoch's validation scores (MODU_EPOCH).
            if cancel.exists():
                return
            if self.validated is not None:
                # The model logs its validation scores after the callbacks' validation-end hooks; by the end of the
                # training epoch they are in callback_metrics. Only an epoch that validated gets scores (the engine
                # validates every few epochs on small datasets).
                self.validated.update({str(key): float(value) for key, value in trainer.callback_metrics.items()
                                       if str(key).startswith("val/") and torch.is_tensor(value)
                                       and value.numel() == 1 and torch.isfinite(value)})
            print("MODU_EPOCH " + json.dumps(dict(
                epoch=trainer.current_epoch + 1, epochs=trainer.max_epochs,
                trainLoss=self.loss_sum / self.loss_batches if self.loss_batches else None,
                lr=float(trainer.optimizers[0].param_groups[0]["lr"]) if trainer.optimizers else None,
                metrics=self.validated or {})), flush=True)

        def on_train_end(self, trainer, pl_module):
            observed["epochsRun"] = trainer.current_epoch
            # The detection recipe divides the rate by 10 when validation mAP stalls.
            observed["finalLearningRate"] = trainer.optimizers[0].param_groups[0]["lr"]
            observed["validation_metrics"] = {str(key): float(value) for key, value in trainer.callback_metrics.items()
                                              if str(key).startswith("val/") and torch.is_tensor(value)
                                              and value.numel() == 1 and torch.isfinite(value)}
            if pl_module.device.type == "cuda":
                observed["peak_reserved_bytes"] = torch.cuda.max_memory_reserved(pl_module.device)

        def on_train_batch_end(self, trainer, pl_module, outputs, batch, batch_idx):
            loss = outputs["loss"] if isinstance(outputs, dict) else outputs
            print("MODU_STEP " + json.dumps([batch_idx, trainer.num_training_batches, float(loss), trainer.current_epoch]), flush=True)
            if loss is not None and bool(torch.isfinite(torch.as_tensor(loss)).all()):
                self.loss_sum += float(loss)
                self.loss_batches += 1
            if cancel.exists():
                trainer.should_stop = True

    if cancel.exists():
        return
    callbacks = list(engine.trainer_params.get("callbacks") or [])
    patience = advanced.get("patience", default_patience(detection, segmentation, recipe, advanced))
    if patience is not None:
        for callback in callbacks:
            if hasattr(callback, "patience"):
                callback.patience = patience
    if detection:
        # GetiTune logs COCO recall at 100 boxes, the same budget served by v2.
        for callback in callbacks:
            if getattr(callback, "monitor", None) == "val/map":
                callback.monitor = "val/mar_100"
    engine.train(max_epochs=recipe["epochs"], seed=seed, precision="32-true",
                 callbacks=[*callbacks, Progress()])
    if cancel.exists():
        return
    if nothing_learned(rounds):
        # The worker log keeps the counts. No model file is written.
        print("No round kept, none told good photos and defects apart: " + json.dumps(rounds), flush=True)
        sys.exit(nothing_learned_exit(recipe))
    if detection:
        observed["checkpoint_metric"] = engine.trainer.checkpoint_callback.monitor
    chosen = recall_checkpoint if recall_checkpoint.is_file() else Path(engine.checkpoint)
    from safetensors.torch import save_file
    checkpoint_state = torch.load(chosen, map_location="cpu", weights_only=False)["state_dict"]
    save_file({k: v.contiguous().clone() for k, v in checkpoint_state.items()}, str(root / "training.safetensors"))
    exported = engine.export(checkpoint=chosen, export_format=ExportFormat.ONNX)
    if cancel.exists():
        return
    artifact = root / ("segmenter.onnx" if segmentation else "detector.onnx" if detection else "classifier.onnx")
    shutil.copyfile(exported, artifact)
    import onnxruntime as ort
    ort.InferenceSession(str(artifact), providers=["CPUExecutionProvider"])
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    if not detection and not segmentation:
        from getitune_cam_export import export_cam
        export_cam(engine, chosen, root, size)
    from training_recipes import SOURCES
    metadata = dict(engine="getitune", recipe=model, device=recipe["device"], task="classification",
                    preset=recipe["preset"], classes=classes, **observed,
                    getitune_version=version("getitune"), input_size=[size, size], mean=mean, std=std, pretrained=recipe["pretrained"],
                    pretrained_source=SOURCES[model] if recipe["pretrained"] else None)
    if initial_digest:
        metadata["initialWeightsSha256"] = initial_digest
    if recipe.get("requirePassEvidence"):
        # Its checkpoints already used validation labels, so this family has no
        # independent release cohort or cross-fitted pass cutoff.
        from pass_cutoff import learned_good
        metadata["passGate"] = dict(cutoff=None, normalClass=learned_good(recipe["normal_classes"]))
    if detection:
        head = engine.model.model.bbox_head.test_cfg
        metadata.update(recipe=model, task="detection", input_size=[size, size], preprocessing="rgb_letterbox_top_left",
                        pad=114, score_floor=head["score_thr"], nms_iou=head["nms"]["iou_threshold"],
                        confidence=float(engine.model.best_confidence_threshold), decoding="graph_xyxy_score_class",
                        pretrained_source=SOURCES[model] if recipe["pretrained"] else None)
    if segmentation:
        metadata.update(task="segmentation",recipe=model,input_size=[size,size],tileSize=recipe["tileSize"],
                        shortEdgeP10At256=recipe["shortEdgeP10At256"],shortEdgeP10At512=recipe["shortEdgeP10At512"],
                        classWeights=weights,learningRate=advanced.get("learningRate", segmentation_learning_rate(recipe)),pretrained_source=SOURCES[model] if recipe["pretrained"] else None)
    effective = dict(model=model, inputSize=size, tileSize=recipe.get("tileSize"), epochs=recipe["epochs"],
                     batchSize=batch, seed=seed, learningRate=settings.get("model.init_args.optimizer.init_args.lr",
                     {"yolox_s":0.001, "yolox_tiny":0.0002, "efficientnet_b3":0.01}.get(model, 0.0049)), classWeights=weights if segmentation else "recipe",
                     augmentation="recipe", pretrained=recipe["pretrained"], warmStart=None)
    if detection or segmentation:
        effective["initialization"] = "warm_start" if advanced.get("warmStart") else "pretrained" if recipe["pretrained"] else "scratch"
        if initial_digest:
            effective["weightsSha256"] = initial_digest
    subset = engine.datamodule.train_subset
    effective["transforms"] = dict(cpu=subset.augmentations_cpu, gpu=subset.augmentations_gpu)
    effective["sampler"] = subset.sampler.class_path
    effective["optimizerStartLearningRate"] = observed["optimizerLearningRate"]
    effective["checkpointSelection"] = observed.get("checkpoint_selection") or dict(
        metric=engine.trainer.checkpoint_callback.monitor)
    if "trainingBudgetSeconds" in recipe:
        effective.update(trainingBudgetSeconds=recipe["trainingBudgetSeconds"],
                         timeBudgetReached=observed.get("timeBudgetReached", False))
    if detection and "inputSizePolicy" in recipe:
        effective["inputSizePolicy"] = recipe["inputSizePolicy"]
    if recipe.get("autoTile"):
        metadata["autoTile"] = True
    if recipe.get("automaticSetting"):
        metadata["automaticSetting"] = dict(recipe["automaticSetting"], epochsRun=observed["epochsRun"], patience=patience)
    if "tileOverlap" in recipe:
        metadata.update(tileSize=recipe["tileSize"], tileOverlap=recipe["tileOverlap"])
        effective.update(tileOverlap=recipe["tileOverlap"], tileReason="small_defects" if recipe.get("autoTile") else "explicit")
    effective.update(advanced)
    if "firstSeed" in recipe:
        # The original seed also records the split draw when custom shares were supplied.
        effective.update(startNumber=2, firstSeed=recipe["firstSeed"])
    effective.update(effectiveBatch=batch, epochsRun=observed["epochsRun"],
                     patience=next((c.patience for c in callbacks if hasattr(c, "patience")), None))
    if oriented:
        metadata.update(family="oriented", recipe="oriented_yolox_tiny")
    if "synthesisCounts" in recipe:
        metadata["synthesisCounts"] = recipe["synthesisCounts"]
    if "enhancement" in recipe:
        metadata["enhancement"] = recipe["enhancement"]
        effective["enhancement"] = recipe["enhancement"]
    if detection or segmentation:
        status = recipe.get("pretrainedWeights") or {}
        used = recipe["pretrained"]
        metadata["pretrainedWeights"] = dict(used=used, reason=None if used else status.get("reason") or "disabled")
    metadata.update(trainingContract=contract, trainingOptions=effective)
    (root / "model_meta.json").write_text(json.dumps(metadata, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    path = Path(sys.argv[1])
    with TemporaryDirectory(dir=path.parent, prefix="getitune-work-") as work:
        fit(path, Path(work))
