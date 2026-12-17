"""Losses. Written for this repository from the published method descriptions:

* DINO (Caron et al., 2021) self-distillation with a centred, sharpened teacher;
* iBOT (Zhou et al., 2022) masked-patch self-distillation, as also used by DINOv2;
* class-balanced cross entropy with effective-number weights (Cui et al., 2019) and label smoothing;
* a patch-level defect-region loss from boxes, and a feature anchor to the original backbone.

No code was copied from the reference implementations.
"""
from __future__ import annotations

import numpy as np
import torch
from torch import nn
from torch import distributed as dist
from torch.nn import functional as F


class DistillationLoss(nn.Module):
    """Cross entropy between a centred, sharpened teacher distribution and the student's."""

    def __init__(self, dim: int, student_temp: float, center_momentum: float):
        super().__init__()
        self.student_temp = student_temp
        self.center_momentum = center_momentum
        self.register_buffer("center", torch.zeros(1, dim))

    def teacher_probs(self, logits: torch.Tensor, temp: float) -> torch.Tensor:
        return F.softmax((logits.float() - self.center) / temp, dim=-1)

    @torch.no_grad()
    def update_center(self, logits: torch.Tensor) -> None:
        """Every rank must call this (it is a collective), also with zero rows."""
        total = torch.cat([logits.float().sum(dim=0), logits.new_tensor([float(len(logits))], dtype=torch.float32)])
        if dist.is_available() and dist.is_initialized():
            dist.all_reduce(total)
        if total[-1] > 0:
            batch_center = (total[:-1] / total[-1]).unsqueeze(0)
            self.center.mul_(self.center_momentum).add_(batch_center, alpha=1 - self.center_momentum)


def dino_loss(loss: DistillationLoss, student_global, student_local, teacher_global, temp: float, crops: int):
    """Every student crop predicts every teacher global crop except the same view."""
    t = loss.teacher_probs(teacher_global, temp).chunk(crops)
    s = [x.float() / loss.student_temp for x in student_global.chunk(crops)]
    if student_local is not None:
        s += [x.float() / loss.student_temp for x in student_local.chunk(student_local.shape[0] // t[0].shape[0])]
    total, pairs = 0.0, 0
    for i, target in enumerate(t):
        for j, logits in enumerate(s):
            if j == i:
                continue
            total = total + torch.sum(-target * F.log_softmax(logits, dim=-1), dim=-1).mean()
            pairs += 1
    return total / pairs


def ibot_loss(loss: DistillationLoss, student_tokens, teacher_tokens, mask: torch.Tensor, temp: float):
    """Masked patches of the student predict the teacher's (unmasked) patches at the same positions.

    ``student_tokens`` and ``teacher_tokens`` are head outputs for ``mask``'s true positions in row-major
    order. Every image with masked patches counts equally, whatever its number of masked patches.
    """
    if not mask.any():
        return student_tokens.sum() * 0.0
    t = loss.teacher_probs(teacher_tokens, temp)
    per_token = torch.sum(-t * F.log_softmax(student_tokens.float() / loss.student_temp, dim=-1), dim=-1)
    image = mask.nonzero()[:, 0]
    counts = mask.sum(1).float()
    weights = 1.0 / counts[image]
    return (per_token * weights).sum() / mask.any(1).sum()


def class_weights(codes: np.ndarray, classes: int, beta: float) -> torch.Tensor:
    counts = np.bincount(codes[codes >= 0], minlength=classes).astype(np.float64)
    if beta <= 0:
        weights = np.ones(classes)
    else:
        effective = (1 - np.power(beta, np.maximum(counts, 1))) / (1 - beta)
        weights = 1 / effective
    weights[counts == 0] = 0
    if weights.sum() > 0:
        weights = weights * (counts > 0).sum() / weights.sum()
    return torch.tensor(weights, dtype=torch.float32)


def weak_loss(logits: torch.Tensor, targets: torch.Tensor, weights: torch.Tensor, smoothing: float):
    valid = targets >= 0
    if not valid.any():
        return logits.sum() * 0.0
    return F.cross_entropy(logits[valid].float(), targets[valid], weight=weights.to(logits.device),
                           label_smoothing=smoothing)


def dense_loss(logits: torch.Tensor, targets: torch.Tensor, mask: torch.Tensor):
    valid = (targets >= 0) & ~mask
    if not valid.any():
        return logits.sum() * 0.0
    return F.binary_cross_entropy_with_logits(logits[valid].float(), targets[valid])


def anchor_loss(cls, patches, reference_cls, reference_patches):
    """1 - cosine similarity of class token and mean patch token to the frozen original backbone."""
    return (2 - F.cosine_similarity(cls.float(), reference_cls.float(), dim=-1).mean()
            - F.cosine_similarity(patches.float().mean(1), reference_patches.float().mean(1), dim=-1).mean())


def gram_anchor(patches, reference):
    """Preserve within-image pairwise cosines of original patch embeddings."""
    with torch.autocast(device_type=patches.device.type, enabled=False):
        student = F.normalize(patches.float(), dim=-1)
        original = F.normalize(reference.detach().float(), dim=-1)
        return F.mse_loss(student @ student.transpose(1, 2),
                          original @ original.transpose(1, 2))
