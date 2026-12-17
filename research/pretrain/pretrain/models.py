"""Backbones (timm DINOv2-with-registers ViTs or ConvNeXt), projection heads, and layer ids.

The backbone stays a plain timm model so that its ``state_dict`` is exactly the layout of the
published timm checkpoint and the product's engines can load an exported file unchanged.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

import torch
from torch import nn
from torch.nn import functional as F
from . import structures
import timm


def sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        while block := stream.read(1 << 22):
            digest.update(block)
    return digest.hexdigest()


def is_vit(model: nn.Module) -> bool:
    return hasattr(model, "blocks") and hasattr(model, "patch_embed")


def build_backbone(model_cfg: dict, drop_path: float | None = None) -> nn.Module:
    arch = model_cfg["arch"]
    kwargs = dict(num_classes=0, drop_path_rate=model_cfg["drop_path"] if drop_path is None else drop_path)
    if "vit" in arch:
        kwargs["dynamic_img_size"] = True
    kwargs.update(model_cfg.get("overrides") or {})
    weights = model_cfg.get("init_weights")
    if weights:
        expected = model_cfg.get("init_sha256")
        actual = sha256(weights)
        if not expected or actual != expected:
            raise ValueError(f"initial weights hash {actual} does not match init_sha256 {expected}")
        # Same loading path as the product's engines (timm pretrained overlay with a local file).
        model = timm.create_model(arch, pretrained=True, pretrained_cfg_overlay={"file": str(weights)}, **kwargs)
    else:
        model = timm.create_model(arch, pretrained=False, **kwargs)
    if model_cfg.get("grad_checkpointing"):
        model.set_grad_checkpointing(True)
    if arch in structures.EXPORT_ARCH.values():
        return model
    return structures.install(model, model_cfg.get("arm", "A0"))


def patch_size(model: nn.Module) -> int:
    if is_vit(model):
        return model.patch_embed.patch_size[0]
    return 32


def layer_ids(model: nn.Module) -> dict[str, int]:
    """Layer id per parameter name: 0 = embeddings, 1..depth = blocks, depth+1 = final norm."""
    names = [n for n, _ in model.named_parameters()]
    out = {}
    if is_vit(model):
        depth = len(model.blocks)
        for name in names:
            match = re.match(r"blocks\.(\d+)\.", name)
            if match:
                out[name] = int(match.group(1)) + 1
            elif name.startswith(("patch_embed", "cls_token", "reg_token", "pos_embed", "mask_token")):
                out[name] = 0
            else:
                out[name] = depth + 1
        return out
    # ConvNeXt-style: stem = 0, then every block of every stage in order
    blocks = []
    for name in names:
        match = re.match(r"stages\.(\d+)\.blocks\.(\d+)\.", name)
        if match:
            blocks.append((int(match.group(1)), int(match.group(2))))
    order = {key: i + 1 for i, key in enumerate(sorted(set(blocks)))}
    last = len(order) + 1
    for name in names:
        match = re.match(r"stages\.(\d+)\.blocks\.(\d+)\.", name)
        down = re.match(r"stages\.(\d+)\.downsample", name)
        if name.startswith("stem"):
            out[name] = 0
        elif match:
            out[name] = order[(int(match.group(1)), int(match.group(2)))]
        elif down:
            out[name] = min(v for (s, _), v in order.items() if s == int(down.group(1)))
        else:
            out[name] = last
    return out


def num_layers(model: nn.Module) -> int:
    return max(layer_ids(model).values()) + 1


def freeze_early(model: nn.Module, count: int) -> None:
    if count <= 0:
        return
    ids = layer_ids(model)
    for name, param in model.named_parameters():
        if ids[name] < count:
            param.requires_grad_(False)


def tokens(model: nn.Module, x: torch.Tensor, mask: torch.Tensor | None = None, mask_token: torch.Tensor | None = None, return_maps=False):
    """(class embedding, patch tokens) of a backbone; ViT patches may be replaced by ``mask_token``."""
    if is_vit(model):
        image = x
        x = model.patch_embed(x)                 # B, H, W, C with dynamic_img_size
        if mask is not None and mask_token is not None:  # also when empty: keeps mask_token in the graph
            b, h, w, c = x.shape
            m = mask.view(b, h, w, 1).to(x.dtype)
            x = x * (1 - m) + mask_token.to(x.dtype).view(1, 1, 1, c) * m
        if getattr(model, "rope", None) is not None:
            return structures.rotary(model, image, x, mask, return_maps)
        x = model._pos_embed(x)
        x = model.patch_drop(x)
        x = model.norm_pre(x)
        x = model.blocks(x)
        x = model.norm(x)
        return x[:, 0], x[:, model.num_prefix_tokens:]
    features = model.forward_features(x)        # B, C, h, w
    pooled = model.forward_head(features, pre_logits=True)
    return pooled, features.flatten(2).transpose(1, 2)


class ProjectionHead(nn.Module):
    """DINO-style MLP with an L2-normalised bottleneck and a weight-normalised prototype layer."""

    def __init__(self, dim: int, out: int, hidden: int, bottleneck: int):
        super().__init__()
        self.mlp = nn.Sequential(nn.Linear(dim, hidden), nn.GELU(), nn.Linear(hidden, hidden), nn.GELU(),
                                 nn.Linear(hidden, bottleneck))
        self.prototypes = nn.Parameter(torch.empty(out, bottleneck))
        nn.init.trunc_normal_(self.prototypes, std=0.02)
        for layer in self.mlp:
            if isinstance(layer, nn.Linear):
                nn.init.trunc_normal_(layer.weight, std=0.02)
                nn.init.zeros_(layer.bias)

    def forward(self, x):
        x = F.normalize(self.mlp(x), dim=-1)
        return F.linear(x, F.normalize(self.prototypes, dim=-1))


class Network(nn.Module):
    """Backbone plus the heads the configured objectives need. Used for student and teacher."""

    def __init__(self, backbone: nn.Module, objective: dict, classes: dict[str, int]):
        super().__init__()
        self.backbone = backbone
        dim = backbone.num_features
        o = objective
        if o["dino_weight"] > 0:
            self.dino_head = ProjectionHead(dim, o["head_dim"], o["head_hidden"], o["head_bottleneck"])
        if o["ibot_weight"] > 0:
            if not is_vit(backbone):
                raise ValueError("masked-patch distillation needs a ViT backbone")
            self.ibot_head = ProjectionHead(dim, o["head_dim"], o["head_hidden"], o["head_bottleneck"])
            self.mask_token = nn.Parameter(torch.zeros(dim))
        if o["weak_weight"] > 0:
            self.weak_heads = nn.ModuleDict({task: nn.Linear(dim, count) for task, count in classes.items() if count})
        if o["dense_weight"] > 0:
            self.dense_head = nn.Linear(dim, 1)
            if hasattr(backbone, "spatial_prior"):
                self.dense4 = nn.Conv2d(32, 1, 1)
                self.dense8 = nn.Conv2d(64, 1, 1)

    def forward(self, global_crops: torch.Tensor, local_crops: torch.Tensor | None = None,
                mask: torch.Tensor | None = None, select: torch.Tensor | None = None) -> dict:
        """All head outputs in one call (keeps DistributedDataParallel's gradient hooks simple).

        ``global_crops``: (G*B, 3, S, S), view-major; ``local_crops``: (L*B, 3, s, s) or None;
        ``mask``: (G*B, N) bool patches replaced by the mask token; ``select``: patches whose masked-patch
        head output is returned (default ``mask``; the teacher passes the student's mask here).
        """
        result = tokens(self.backbone, global_crops, mask, getattr(self, "mask_token", None),
                        return_maps=getattr(self.backbone, "arm", "A0") in ("A1", "A3"))
        cls, patches = result[:2]
        extra = result[2] if len(result) > 2 else {}
        out = {"cls": cls, "patches": patches}
        if hasattr(self, "dino_head"):
            out["dino_global"] = self.dino_head(cls)
            if local_crops is not None and len(local_crops):
                local_cls, _ = tokens(self.backbone, local_crops)
                out["dino_local"] = self.dino_head(local_cls)
        if hasattr(self, "ibot_head"):
            chosen = select if select is not None else mask
            out["ibot"] = self.ibot_head(patches[chosen] if chosen is not None else patches.flatten(0, 1))
        if hasattr(self, "weak_heads"):
            out["weak"] = {task: head(cls) for task, head in self.weak_heads.items()}
        if hasattr(self, "dense_head"):
            out["dense"] = self.dense_head(patches).squeeze(-1)
        if "map4" in extra and hasattr(self, "dense4"):
            out["dense4"] = self.dense4(extra["map4"]).flatten(1)
            out["dense8"] = self.dense8(extra["map8"]).flatten(1)
        if "balance" in extra:
            out["balance"] = extra["balance"]
        return out


def backbone_state(network_or_backbone: nn.Module) -> dict[str, torch.Tensor]:
    module = getattr(network_or_backbone, "module", network_or_backbone)
    module = getattr(module, "backbone", module)
    return {k: v.detach().cpu().contiguous() for k, v in module.state_dict().items()}
