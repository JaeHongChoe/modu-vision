"""Research-only spatial, sparse-token and low-rank adapters for rotary timm ViTs."""
from types import MethodType

import timm
from timm.models import register_model
import torch
from torch import nn
from torch.nn import functional as F
from torch.utils.checkpoint import checkpoint


class SpatialPrior(nn.Module):
    def __init__(self, dim):
        super().__init__()
        self.four = nn.Sequential(nn.Conv2d(3, 32, 4, 4), nn.GroupNorm(4, 32), nn.GELU())
        self.eight = nn.Sequential(nn.Conv2d(32, 64, 2, 2), nn.GroupNorm(8, 64), nn.GELU())
        self.inject = nn.Conv2d(64, dim, 2, 2)
        nn.init.zeros_(self.inject.weight)
        nn.init.zeros_(self.inject.bias)
        self.context4 = nn.Conv2d(dim, 32, 1)
        self.context8 = nn.Conv2d(dim, 64, 1)

    def features(self, image, mask):
        if mask is not None:
            grid = mask.reshape(len(image), 1, image.shape[-2] // 16, image.shape[-1] // 16)
            image = image * (1 - F.interpolate(grid.float(), size=image.shape[-2:])).to(image.dtype)
        four = self.four(image)
        return four, self.eight(four)


class ExpertMLP(nn.Module):
    def __init__(self, original, dim, rank=16, experts=4):
        super().__init__()
        self.original = original
        self.router = nn.Linear(dim, experts)
        self.down = nn.Linear(dim, (experts + 1) * rank, bias=False)
        self.up = nn.Parameter(torch.zeros(experts + 1, rank, dim))
        self.rank = rank

    def forward(self, tokens):
        gates = self.router(tokens).softmax(-1)
        activations = F.gelu(self.down(tokens).unflatten(-1, (-1, self.rank)))
        updates = torch.einsum("bner,erd->bned", activations, self.up)
        routed = (gates.unsqueeze(-1) * updates[:, :, 1:]).sum(2)
        return self.original(tokens) + updates[:, :, 0] + routed


def sparse_block(block, x, rope, shape, prefix):
    """Attend to coarse pooled context and the highest-contrast native tokens."""
    h, w = shape
    native = x[:, prefix:]
    grid = native.transpose(1, 2).reshape(len(x), -1, h, w)
    pooled = F.avg_pool2d(grid, 2, 2, ceil_mode=True, count_include_pad=False)
    expanded = pooled.repeat_interleave(2, 2).repeat_interleave(2, 3)[:, :, :h, :w]
    context = expanded.flatten(2).transpose(1, 2)
    scores = (native - context).float().square().mean(-1)
    indices = scores.topk(max(1, native.shape[1] // 4), sorted=False).indices
    gather = indices.unsqueeze(-1).expand(-1, -1, native.shape[-1])
    coarse = pooled.flatten(2).transpose(1, 2)
    selected = native.gather(1, gather)
    inputs = torch.cat((x[:, :prefix], coarse, selected), dim=1)
    coarse_ids = torch.arange(h*w, device=x.device).reshape(h, w)[::2, ::2].flatten()
    positions = torch.cat((coarse_ids.expand(len(x), -1), indices), dim=1)
    updated = block(inputs, rope=rope[positions].unsqueeze(1))
    slots = len(coarse_ids)
    coarse_delta = (updated[:, prefix:prefix+slots] - coarse).transpose(1, 2).reshape_as(pooled)
    delta = coarse_delta.repeat_interleave(2, 2).repeat_interleave(2, 3)[:, :, :h, :w]
    output = (native + delta.flatten(2).transpose(1, 2)).scatter(1, gather, updated[:, prefix+slots:])
    return torch.cat((updated[:, :prefix], output), dim=1)


def install(model, arm):
    model.arm = arm
    if arm == "A1":
        model.spatial_prior = SpatialPrior(model.num_features)
    elif arm == "A2":
        model.register_buffer("sparse_fraction", torch.tensor(0.))
    elif arm == "A3":
        for block in model.blocks[-4:]:
            block.mlp = ExpertMLP(block.mlp, model.num_features)
    elif arm != "A0":
        raise ValueError(f"unsupported foundation arm {arm}")
    if arm != "A0":
        model.forward_features = MethodType(structured_features, model)
    return model


def structured_features(model, image):
    return rotary(model, image, model.patch_embed(image), None, all_tokens=True)


def _registered(arm, pretrained, **kwargs):
    """Strict local export reload. Research architectures never download weights."""
    from safetensors.torch import load_file
    overlay = kwargs.pop("pretrained_cfg_overlay", None) or {}
    kwargs.pop("pretrained_cfg", None)
    kwargs.pop("cache_dir", None)
    net = timm.create_model("vit_large_patch16_dinov3.lvd1689m", pretrained=False, **kwargs)
    install(net, arm)
    if pretrained:
        if not overlay.get("file"):
            raise ValueError("research weights require an explicit local file")
        net.load_state_dict(load_file(str(overlay["file"])), strict=True)
    return net


@register_model
def vit_large_patch16_dinov3_spatial(pretrained=False, **kwargs):
    return _registered("A1", pretrained, **kwargs)


@register_model
def vit_large_patch16_dinov3_sparse(pretrained=False, **kwargs):
    return _registered("A2", pretrained, **kwargs)


@register_model
def vit_large_patch16_dinov3_experts(pretrained=False, **kwargs):
    return _registered("A3", pretrained, **kwargs)


EXPORT_ARCH = {"A1": "vit_large_patch16_dinov3_spatial",
               "A2": "vit_large_patch16_dinov3_sparse",
               "A3": "vit_large_patch16_dinov3_experts"}


def rotary(model, image, embedded, mask, return_maps=False, all_tokens=False):
    spatial = getattr(model, "spatial_prior", None)
    shape = embedded.shape[1:3]
    if spatial is not None:
        four, eight = spatial.features(image, mask)
        embedded = embedded + spatial.inject(eight).permute(0, 2, 3, 1)
    x, rope = model._pos_embed(embedded)
    x = model.norm_pre(x)
    fraction = float(model.sparse_fraction) if hasattr(model, "sparse_fraction") else 0.
    auxiliary = []
    for index, block in enumerate(model.blocks):
        rotation = rope[index] if getattr(model, "rope_mixed", False) and rope is not None else rope
        def run(state, block=block, rotation=rotation, index=index):
            if fraction == 0 or index % 4 == 0:
                return block(state, rope=rotation)
            sparse = sparse_block(block, state, rotation, shape, model.num_prefix_tokens)
            if fraction >= 1:
                return sparse
            return torch.lerp(block(state, rope=rotation), sparse, fraction)
        if isinstance(block.mlp, ExpertMLP) and return_maps:
            # Penalise batch concentration using the actual normalized MLP input.
            def collect(module, inputs):
                prob = module.router(inputs[0]).float().softmax(-1).mean((0, 1))
                auxiliary.append(prob.numel() * prob.square().sum() - 1)
            hook = block.mlp.register_forward_pre_hook(collect)
        else:
            hook = None
        try:
            if model.grad_checkpointing and torch.is_grad_enabled() and hook is None:
                x = checkpoint(run, x, use_reentrant=False)
            else:
                x = run(x)
        finally:
            if hook is not None:
                hook.remove()
    x = model.norm(x)
    if all_tokens:
        return x
    patches = x[:, model.num_prefix_tokens:]
    if not return_maps:
        return x[:, 0], patches
    extra = {}
    if auxiliary:
        extra["balance"] = torch.stack(auxiliary).mean()
    if spatial is not None:
        grid = patches.transpose(1, 2).reshape(len(image), -1, *shape)
        extra["map4"] = four + F.interpolate(spatial.context4(grid), size=four.shape[-2:])
        extra["map8"] = eight + F.interpolate(spatial.context8(grid), size=eight.shape[-2:])
    return x[:, 0], patches, extra
