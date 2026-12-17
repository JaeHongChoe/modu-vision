"""Published facts for the detector candidates, checked against the sources on 2026-12-04.

Hashes are the integrity values the publishers embed (MD5 for RF-DETR). No publisher
published a SHA-256 for these files. This module does not download anything.
"""

from __future__ import annotations

APACHE = (
    "Apache License\n"
    "Version 2.0, January 2004\n"
    "http://www.apache.org/licenses/"
)

# GitHub API license.spdx_id on 2026-12-04, and the first licence lines of each LICENSE file.
SOURCE_LICENSES = {
    "rf-detr": {
        "repository": "https://github.com/roboflow/rf-detr",
        "branch": "develop",
        "spdx": "Apache-2.0",
        "quoted": APACHE,
        "note": (
            "The rfdetr package, Nano/Small/Medium/Large detection, and every RF-DETR-Seg "
            "size are Apache-2.0. Atto, Femto, Pico, XL and 2XL detection ship only in "
            "rfdetr[plus] under the Roboflow Platform Model License 1.0."
        ),
    },
    "d-fine": {
        "repository": "https://github.com/Peterande/D-FINE",
        "branch": "master",
        "spdx": "Apache-2.0",
        "quoted": APACHE,
        "note": (
            "README licence note: checkpoints trained or pretrained on Objects365 "
            "(*_obj365, *_obj2coco) may be subject to the Objects365 dataset terms and "
            "should not be assumed to be commercially cleared under the D-FINE licence."
        ),
    },
    "rt-detr": {
        "repository": "https://github.com/lyuwenyu/RT-DETR",
        "branch": "main",
        "spdx": "Apache-2.0",
        "quoted": APACHE,
        "note": (
            "Use the original repository. Ultralytics wrappers of RT-DETR are AGPL-3.0 "
            "and are out of scope."
        ),
    },
}

# Objects365 site, downloaded 2026-12-04 from https://www.objects365.org/download.html
OBJECTS365_TERMS = (
    "The Objects365 dataset is available for the academic purpose only. "
    "Annotations and the website are licensed under a Creative Commons Attribution 4.0 License. "
    "The consortium does not own the copyright of the images. You will NOT distribute the images."
)

# https://cocodataset.org/dataset/termsofuse.htm, downloaded 2026-12-04
COCO_TERMS = (
    "The annotations in this dataset along with this website belong to the COCO Consortium "
    "and are licensed under a Creative Commons Attribution 4.0 License. "
    "The COCO Consortium does not own the copyright of the images. "
    "Use of the images must abide by the Flickr Terms of Use."
)

# facebookresearch/dinov2 README, line 660, fetched 2026-12-04
DINOV2_TERMS = "DINOv2 code and model weights are released under the Apache License 2.0."


def weight(
    name, url, trained_on, size, accuracy, latency, hash_value=None, hash_kind=None, notes="",
):
    return {
        "name": name,
        "url": url,
        "trained_on": trained_on,
        "input_size": size,
        "accuracy": accuracy,
        "latency": latency,
        "published_hash": hash_value,
        "hash_kind": hash_kind,
        "notes": notes,
    }


RF_DETR = {
    "family": "rf-detr",
    "backbone": "DINOv2 ViT (Apache-2.0 weights). Atto/Femto/Pico use PE-Core-T and are out of scope.",
    "freeze": (
        "ModelConfig.freeze_encoder (default False) sets backbone encoder parameters "
        "requires_grad=False. TrainConfig.lr_encoder is a separate encoder learning rate "
        "(default 1.5e-4) with lr_vit_layer_decay (default 0.8). Partial unfreeze is an "
        "operator schedule on top of those two controls, not a named trainer stage."
    ),
    "onnx": {
        "opset": 17,
        "dynamic_batch": True,
        "input": "input, NCHW float, ImageNet mean/std",
        "outputs": "dets (normalised cxcywh) and labels (raw logits). Match by name.",
        "problems": (
            "Official COCO checkpoints use sparse category ids and background_class_id=None; "
            "a decoder that assumes the last slot is background mislabels COCO weights. "
            "num_classes == 3 makes the logit width equal the box width, so positional "
            "matching swaps the two tensors. INT8 that quantises LayerNorm and elementwise "
            "ops costs 9.65 mAP on Nano and 12.14 on Small in the publisher's 500-image check; "
            "restricting to MatMul/Gemm recovers most of it. Publisher CPU timing (AMD EPYC "
            "7B12, 4 physical cores, ONNX Runtime 1.22.1, RFDETRSmall fp32): 335.9 ms end to end."
        ),
    },
    "install": [
        "rfdetr (Apache-2.0), Python >= 3.10",
        "torch>=2.2 BSD-3-Clause, torchvision>=0.17 BSD-3-Clause",
        "onnx>=1.16 Apache-2.0 and onnxruntime MIT for the onnx extra",
        "supervision>=0.29 MIT, pydantic MIT, numpy BSD, pillow HPND-style",
        "train extra pulls peft Apache-2.0 and pytorch_lightning Apache-2.0",
    ],
    "weights": [
        weight(
            "rf-detr-nano",
            "https://repo.roboflow.com/rfdetr/nano_coco/checkpoint_best_regular.pth",
            "COCO detection",
            384,
            "COCO AP50 67.6, AP50:95 48.4; RF100-VL AP50 85.0, AP 57.7",
            "2.3 ms, NVIDIA T4, TensorRT FP16, batch 1",
            "fb6504cce7fbdc783f7a46991f07639f",
            "md5",
            "30.5M params. Apache-2.0.",
        ),
        weight(
            "rf-detr-small",
            "https://repo.roboflow.com/rfdetr/small_coco/checkpoint_best_regular.pth",
            "COCO detection",
            512,
            "COCO AP50 72.1, AP50:95 53.0; RF100-VL AP50 86.7, AP 60.2",
            "3.5 ms, NVIDIA T4, TensorRT FP16, batch 1",
            "fb37061c1af7bace359c91b723a8d5c1",
            "md5",
            "32.1M params. Apache-2.0.",
        ),
        weight(
            "rf-detr-medium",
            "https://repo.roboflow.com/rfdetr/medium_coco/checkpoint_best_regular.pth",
            "COCO detection",
            576,
            "COCO AP50 73.6, AP50:95 54.7; RF100-VL AP50 87.4, AP 61.2",
            "4.4 ms, NVIDIA T4, TensorRT FP16, batch 1",
            "7223f764a87b863f02eb8d52bf0ce2ee",
            "md5",
            "33.7M params. Apache-2.0.",
        ),
        weight(
            "rf-detr-seg-nano",
            "https://repo.roboflow.com/rfdetr/rf-detr-seg-n-ft.pth",
            "COCO instance segmentation",
            312,
            "COCO mask AP50 63.0, AP50:95 40.3",
            "3.4 ms, NVIDIA T4, TensorRT FP16, batch 1",
            "9995497791d0ff1664a1d9ddee9cfd20",
            "md5",
            "33.6M params. Apache-2.0. Patch size 12.",
        ),
        weight(
            "rf-detr-seg-small",
            "https://repo.roboflow.com/rfdetr/rf-detr-seg-s-ft.pth",
            "COCO instance segmentation",
            384,
            "COCO mask AP50 66.2, AP50:95 43.1",
            "4.4 ms, NVIDIA T4, TensorRT FP16, batch 1",
            "0a2a3006381d0c42853907e700eadd08",
            "md5",
            "33.7M params. Apache-2.0.",
        ),
        weight(
            "rf-detr-seg-medium",
            "https://repo.roboflow.com/rfdetr/rf-detr-seg-m-ft.pth",
            "COCO instance segmentation",
            432,
            "COCO mask AP50 68.4, AP50:95 45.3",
            "5.9 ms, NVIDIA T4, TensorRT FP16, batch 1",
            "a49af1562c3719227ad43d0ca53b4c7a",
            "md5",
            "35.7M params. Apache-2.0.",
        ),
        weight(
            "rf-detr-base-o365",
            "https://repo.roboflow.com/rfdetr/top-secret-1234/lwdetr_dinov2_small_o365_checkpoint.pth",
            "Objects365",
            None,
            "publisher does not report a COCO number for this file",
            "not stated",
            "d93f4921ccbb0f0a2e4364bed290892b",
            "md5",
            "Academic-only lineage. Do not use as a product initialisation.",
        ),
    ],
}

D_FINE = {
    "family": "d-fine",
    "backbone": "HGNetv2, ImageNet-pretrained (PaddleDetection, Apache-2.0 code). Not DINOv2.",
    "freeze": (
        "No frozen-backbone flag. The COCO configs give the backbone its own AdamW group "
        "matched by '^(?=.*backbone)(?!.*norm|bn).*$' at a lower learning rate than the "
        "decoder (example in the L config discussion: backbone 2.5e-5 against decoder 5e-4 "
        "at the doubled batch). Setting that group's lr to 0 is the freeze. Partial unfreeze "
        "is a later edit of the same regex, not a trainer stage."
    ),
    "onnx": {
        "opset": 16,
        "dynamic_batch": True,
        "input": "images plus orig_target_sizes",
        "outputs": "labels, boxes, scores",
        "problems": (
            "Export script tools/deployment/export_onnx.py uses dynamic axes and optional "
            "onnxsim. Deformable attention is implemented as grid sampling; ONNX Runtime CPU "
            "has no fast kernel for grid_sample and falls back to a slow reference. The "
            "sibling RT-DETRv2 repository documents a discrete_sampling variant that replaces "
            "grid_sample with index_select for this reason. D-FINE does not publish that variant."
        ),
    },
    "install": [
        "clone Peterande/D-FINE (Apache-2.0); no pip distribution",
        "torch>=2.0.1 BSD-3-Clause, torchvision>=0.15.2 BSD-3-Clause",
        "faster-coco-eval Apache-2.0, PyYAML MIT, tensorboard Apache-2.0, scipy BSD",
        "transformers Apache-2.0, loguru MIT, calflops MIT",
        "onnx Apache-2.0 and onnxsim Apache-2.0 for export",
    ],
    "weights": [
        weight(
            "dfine_n_coco",
            "https://github.com/Peterande/storage/releases/download/dfinev1.0/dfine_n_coco.pth",
            "COCO",
            640,
            "COCO AP 42.8",
            "2.12 ms, single T4, TensorRT 10.4.0, FP16, batch 1; 472 FPS claimed",
            None,
            None,
            "4M params, 7 GFLOPs. No published hash. Apache-2.0 lineage (COCO + ImageNet).",
        ),
        weight(
            "dfine_s_coco",
            "https://github.com/Peterande/storage/releases/download/dfinev1.0/dfine_s_coco.pth",
            "COCO",
            640,
            "COCO AP 48.5",
            "3.49 ms, single T4, TensorRT 10.4.0, FP16, batch 1",
            None,
            None,
            "10M params, 25 GFLOPs. No published hash.",
        ),
        weight(
            "dfine_m_coco",
            "https://github.com/Peterande/storage/releases/download/dfinev1.0/dfine_m_coco.pth",
            "COCO",
            640,
            "COCO AP 52.3",
            "5.62 ms, single T4, TensorRT 10.4.0, FP16, batch 1",
            None,
            None,
            "19M params, 57 GFLOPs. No published hash.",
        ),
        weight(
            "dfine_s_obj2coco",
            "https://github.com/Peterande/storage/releases/download/dfinev1.0/dfine_s_obj2coco.pth",
            "Objects365 then COCO",
            640,
            "COCO AP 50.7",
            "3.49 ms, same T4 protocol",
            None,
            None,
            "Academic-only Objects365 lineage. Publisher recommends it for fine-tuning and also warns it can overfit simple categories.",
        ),
        weight(
            "dfine_m_obj2coco",
            "https://github.com/Peterande/storage/releases/download/dfinev1.0/dfine_m_obj2coco.pth",
            "Objects365 then COCO",
            640,
            "COCO AP 55.1",
            "5.62 ms, same T4 protocol",
            None,
            None,
            "Academic-only Objects365 lineage.",
        ),
    ],
}

RT_DETRV2 = {
    "family": "rt-detrv2",
    "backbone": "ResNet-vd (PaddleClas/PaddleDetection, Apache-2.0 code), not DINOv2.",
    "freeze": (
        "No frozen-backbone flag. Tuning is `tools/train.py -t checkpoint`. The included "
        "YAML optimiser groups can drop the backbone learning rate to zero. Partial unfreeze "
        "is an operator edit of that group."
    ),
    "onnx": {
        "opset": 16,
        "dynamic_batch": True,
        "input": "images plus orig_target_sizes",
        "outputs": "labels, boxes, scores",
        "problems": (
            "tools/export_onnx.py, opset 16, dynamic axes, optional onnxsim. The model zoo "
            "documents grid_sampling versus discrete_sampling: discrete_sampling uses "
            "index_select so TensorRT 8.4 and older, and CPU ONNX Runtime, avoid grid_sample. "
            "RT-DETRv2-S_dsp is the small discrete variant (COCO AP 47.4 against 48.1). "
            "Use the _dsp checkpoint for the CPU comparison if grid_sample dominates latency."
        ),
    },
    "install": [
        "clone lyuwenyu/RT-DETR and use rtdetrv2_pytorch (Apache-2.0)",
        "torch>=2.0.1 BSD-3-Clause, torchvision>=0.15.2 BSD-3-Clause",
        "faster-coco-eval Apache-2.0, PyYAML MIT, tensorboard Apache-2.0, scipy BSD",
        "pycocotools BSD-2-Clause, onnx Apache-2.0",
        "requirements.txt names onnxruntime-gpu; the CPU study installs onnxruntime (MIT) instead",
    ],
    "weights": [
        weight(
            "rtdetrv2_r18vd_120e_coco",
            "https://github.com/lyuwenyu/storage/releases/download/v0.2/rtdetrv2_r18vd_120e_coco_rerun_48.1.pth",
            "COCO",
            640,
            "COCO AP 48.1, AP50 65.1",
            "217 FPS, single T4, TensorRT >= 8.5.1, FP16, batch 1",
            None,
            None,
            "20M params. Small. No published hash. grid_sampling.",
        ),
        weight(
            "rtdetrv2_r18vd_dsp",
            "https://github.com/lyuwenyu/storage/releases/download/v0.1/rtdetrv2_r18vd_dsp_3x_coco.pth",
            "COCO",
            640,
            "COCO AP 47.4, AP50 64.8",
            "publisher says the speed effect depends on the device; discrete sampling avoids grid_sample",
            None,
            None,
            "Preferred CPU export of the small model. No published hash.",
        ),
        weight(
            "rtdetrv2_r34vd_120e_coco",
            "https://github.com/lyuwenyu/storage/releases/download/v0.1/rtdetrv2_r34vd_120e_coco_ema.pth",
            "COCO",
            640,
            "COCO AP 49.9, AP50 67.5",
            "161 FPS, same T4 protocol",
            None,
            None,
            "31M params. Marked M* in the model zoo. No published hash.",
        ),
        weight(
            "rtdetrv2_r50vd_m",
            "https://github.com/lyuwenyu/storage/releases/download/v0.1/rtdetrv2_r50vd_m_7x_coco_ema.pth",
            "COCO",
            640,
            "COCO AP 51.9, AP50 69.9",
            "145 FPS, same T4 protocol",
            None,
            None,
            "36M params. Medium. No published hash.",
        ),
    ],
}

FAMILIES = {"rf-detr": RF_DETR, "d-fine": D_FINE, "rt-detrv2": RT_DETRV2}

# Smallest two sizes the CPU study exports. Objects365 files are listed, not selected.
CPU_EXPORT_TARGETS = (
    "rf-detr-nano",
    "rf-detr-small",
    "dfine_n_coco",
    "dfine_s_coco",
    "rtdetrv2_r18vd_dsp",
    "rtdetrv2_r34vd_120e_coco",
)


def commercial_weights(family):
    """Weights whose published training set is COCO or COCO segmentation only."""
    blocked = ("objects365", "obj2coco", "obj365")
    return [
        item for item in FAMILIES[family]["weights"]
        if not any(token in item["trained_on"].lower() or token in item["name"] for token in blocked)
    ]
