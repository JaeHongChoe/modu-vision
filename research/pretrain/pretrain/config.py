"""Run configuration: JSON files merged over defaults, with dotted command-line overrides.

Every field has a default here so that a run's resolved configuration (written to the run
registry) is complete and a run can be reproduced from that one file.
"""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

DEFAULTS: dict[str, Any] = {
    "seed": 0,
    "data": {
        "manifest": None,            # TSV, see pretrain.manifest
        "shard_index": None,         # optional index.json written by pretrain.shards
        "image_root": None,          # root for relative paths when reading loose files
        "split": "train",
        "licence_classes": ["A", "B", "D", "P"],  # P = private archive, see the design document
        "forbidden_sources": ["visa", "mvtec-ad", "mvtec-ad2", "mvtec-loco", "real-iad", "mpdd",
                              "kolektorsdd", "kolektorsdd2"],
        "source_weights": {},        # source id -> weight; missing sources get weight "default_weight"
        "default_weight": 1.0,
        "group_cap": 64,             # maximum draws per group key per epoch (0 = no cap)
        "epoch_images": None,        # images per epoch; None = number of eligible rows
        "locality_shards": 32,       # shards read concurrently when ordering by shard (0 = random order)
        "workers": 4,
        "prefetch": 2,
    },
    "crops": {
        "global_size": 224,
        "global_count": 2,
        "local_size": 98,
        "local_count": 6,
        # Area fraction of the stored image, then capped so that a crop is never shrunk by more
        # than max_downscale (crop side in stored pixels / output side).
        "global_scale": [0.25, 1.0],
        "local_scale": [0.05, 0.25],
        "max_downscale": 2.0,
        "mode": "capped",            # capped | tile (native resolution) | whole (standard random-resized crop)
        "flip": True,
        "rot90": True,
        "colour_jitter": 0.2,
        "grayscale_p": 0.1,
        "blur_p": 0.2,
    },
    "model": {
        "arm": "A0",
        "arch": "vit_small_patch14_reg4_dinov2",   # timm name; or convnext_tiny etc.
        "init_weights": None,        # local safetensors file of the starting backbone
        "init_sha256": None,         # required when init_weights is set
        "overrides": {},             # extra timm.create_model kwargs (tests use a tiny ViT)
        "drop_path": 0.1,
        "freeze_layers": 0,          # layer ids 0..k-1 frozen (0 = embeddings)
        "grad_checkpointing": False,
    },
    "objective": {
        "dino_weight": 1.0,          # (a) self-distillation on the class token
        "ibot_weight": 1.0,          # (a) masked-patch self-distillation (ViT only)
        "weak_weight": 0.0,          # (b) phenomenon / material heads
        "dense_weight": 0.0,         # (d) patch-level defect-region head from boxes
        "gram_weight": 0.0,
        "anchor_weight": 0.0,        # feature anchor to the original backbone (against forgetting)
        "head_dim": 4096,
        "head_hidden": 2048,
        "head_bottleneck": 256,
        "student_temp": 0.1,
        "teacher_temp": [0.04, 0.07],   # warm-up from first to second value
        "teacher_temp_warmup_fraction": 0.1,
        "center_momentum": 0.9,
        "mask_ratio": [0.1, 0.5],
        "mask_probability": 0.5,
        "weak_tasks": ["phenomenon", "material"],
        "label_smoothing": 0.1,
        "class_balance_beta": 0.999,   # effective-number class weights (0 = unweighted)
    },
    "optim": {
        "base_lr": 5e-5,             # per 256 images of effective batch
        "min_lr_fraction": 0.1,
        "head_lr_multiplier": 10.0,  # heads start from scratch
        "weight_decay": 0.04,
        "layer_decay": 0.75,
        "warmup_images": 100000,
        "clip_grad": 3.0,
        "betas": [0.9, 0.999],
        "ema": [0.996, 1.0],         # teacher momentum, cosine from first to second
    },
    "train": {
        "epochs": 1,
        "batch_per_device": 32,
        "accumulate": 1,
        "precision": "bf16",         # bf16 | fp16 | fp32 (CPU runs use fp32)
        "device": "auto",            # auto | cuda | cpu
        "checkpoint_every_steps": 500,
        "keep_checkpoints": 3,
        "log_every_steps": 10,
        "max_steps": None,           # stop early (smoke tests); the schedule still uses the full length
        "drift_every_steps": 200,
        "drift_probe": None,         # manifest TSV of fixed probe images
        "drift_probe_count": 64,
        "drift_floor": 0.0,          # stop when teacher/original class-token cosine falls below
    },
    "runs_root": "runs",
}


def merge(base: dict, update: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in update.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict) and key not in ("source_weights", "overrides"):
            out[key] = merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def parse_override(text: str) -> tuple[list[str], Any]:
    key, _, raw = text.partition("=")
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        value = raw
    return key.split("."), value


def load(path: str | Path | None, overrides: list[str] = ()) -> dict:
    config = copy.deepcopy(DEFAULTS)
    if path:
        loaded = json.loads(Path(path).read_text(encoding="utf-8"))
        config = merge(config, {k: v for k, v in loaded.items() if not k.startswith("_")})  # "_comment" keys
    for item in overrides:
        keys, value = parse_override(item)
        node = config
        for key in keys[:-1]:
            node = node.setdefault(key, {})
        node[keys[-1]] = value
    unknown = _unknown_keys(config, DEFAULTS)
    if unknown:
        raise KeyError(f"Unknown configuration keys: {', '.join(unknown)}")
    return config


def _unknown_keys(config: dict, defaults: dict, prefix: str = "") -> list[str]:
    out = []
    for key, value in config.items():
        if key not in defaults:
            out.append(prefix + key)
        elif isinstance(value, dict) and isinstance(defaults[key], dict) and key not in ("source_weights", "overrides"):
            out += _unknown_keys(value, defaults[key], prefix + key + ".")
    return out


def digest(config: dict) -> str:
    return hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()[:12]
