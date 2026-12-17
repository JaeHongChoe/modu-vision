"""Parameter groups with layer-wise learning-rate decay, and the schedules."""
from __future__ import annotations

import math

import torch

from .models import layer_ids, num_layers


def param_groups(student, optim_cfg: dict) -> list[dict]:
    """Backbone layers get ``layer_decay ** (top - id)``; heads get ``head_lr_multiplier``."""
    backbone = student.backbone
    ids = layer_ids(backbone)
    top = num_layers(backbone) - 1
    groups: dict[tuple, dict] = {}
    for name, param in student.named_parameters():
        if not param.requires_grad:
            continue
        if name.startswith("backbone."):
            layer = ids[name[len("backbone."):]]
            scale = optim_cfg["layer_decay"] ** (top - layer)
        elif name == "mask_token":
            scale = optim_cfg["layer_decay"] ** top
        else:
            layer, scale = "head", optim_cfg["head_lr_multiplier"]
        no_decay = param.ndim <= 1 or name.endswith(("cls_token", "reg_token", "pos_embed", "mask_token"))
        key = (scale, no_decay)
        group = groups.setdefault(key, {"params": [], "lr_scale": scale,
                                        "weight_decay": 0.0 if no_decay else optim_cfg["weight_decay"]})
        group["params"].append(param)
    return list(groups.values())


def build_optimizer(student, optim_cfg: dict) -> torch.optim.Optimizer:
    return torch.optim.AdamW(param_groups(student, optim_cfg), lr=0.0, betas=tuple(optim_cfg["betas"]))


def cosine(start: float, end: float, step: int, total: int) -> float:
    if total <= 0:
        return end
    progress = min(1.0, step / total)
    return end + (start - end) * 0.5 * (1 + math.cos(math.pi * progress))


class Schedule:
    """Learning rate scaled by effective batch, linear warm-up measured in images, cosine decay."""

    def __init__(self, optim_cfg: dict, objective: dict, effective_batch: int, total_steps: int):
        self.peak = optim_cfg["base_lr"] * effective_batch / 256
        self.floor = self.peak * optim_cfg["min_lr_fraction"]
        self.warmup = min(total_steps, math.ceil(optim_cfg["warmup_images"] / effective_batch))
        self.total = max(1, total_steps)
        self.ema = optim_cfg["ema"]
        self.temps = objective["teacher_temp"]
        self.temp_warmup = int(objective["teacher_temp_warmup_fraction"] * total_steps)

    def lr(self, step: int) -> float:
        if step < self.warmup:
            return self.peak * (step + 1) / self.warmup
        return cosine(self.peak, self.floor, step - self.warmup, self.total - self.warmup)

    def momentum(self, step: int) -> float:
        return cosine(self.ema[0], self.ema[1], step, self.total)

    def teacher_temp(self, step: int) -> float:
        if step < self.temp_warmup:
            return self.temps[0] + (self.temps[1] - self.temps[0]) * step / self.temp_warmup
        return self.temps[1]

    def apply(self, optimizer, step: int) -> float:
        lr = self.lr(step)
        for group in optimizer.param_groups:
            group["lr"] = lr * group["lr_scale"]
        return lr
