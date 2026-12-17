"""Offline DINOv2 patch matching with a bounded reference bank."""

from math import sqrt

import torch
from torch import nn
from torch.nn import functional as F

if __package__:
    from .patchcore_tiles import tiles
else:
    from patchcore_tiles import tiles


class DinoNeighbours(nn.Module):
    def __init__(self, encoder):
        super().__init__()
        self.encoder = encoder.requires_grad_(False)
        self.register_buffer("bank", torch.empty(0))

    def patches(self, batch):
        image = F.interpolate(batch, size=(448, 448), mode="bilinear", align_corners=False)
        tokens = self.encoder.prepare_tokens(image)
        for block in self.encoder.blocks:
            tokens = block(tokens)
        patches = self.encoder.norm(tokens)[:, 1 + self.encoder.num_register_tokens:]
        return patches

    @staticmethod
    def foreground(tokens):
        # Approximate the first per-photo principal direction with power iteration.
        centered = tokens - tokens.mean(1, keepdim=True)
        direction = centered[:, 0, :, None]
        for _ in range(8):
            direction = F.normalize(centered.transpose(1, 2) @ (centered @ direction), dim=1)
        projection = (centered @ direction).reshape(-1, 1, 32, 32)
        center = projection[:, :, 8:24, 8:24].mean((-2, -1), keepdim=True)
        mask = (torch.where(center >= 0, projection, -projection) > 0).float()
        dilated = F.max_pool2d(mask, 3, stride=1, padding=1)
        closed = -F.max_pool2d(-F.max_pool2d(dilated, 3, 1, 1), 3, 1, 1)
        # Uniform features carry no segmentation information.
        return torch.where(closed.sum((-2, -1), keepdim=True) > 0, closed, 1).flatten(1).bool()

    @staticmethod
    def views(image, few_shot):
        yield image
        if few_shot:
            diagonal = sqrt(.5)
            matrix = image.new_tensor([[[diagonal, -diagonal, 0], [diagonal, diagonal, 0]]])
            grid = F.affine_grid(matrix, image.size(), align_corners=False)
            rotated = F.grid_sample(image, grid, padding_mode="reflection", align_corners=False)
            yield rotated
            for quarter in range(1, 4):
                yield image.rot90(quarter, (-2, -1))
                yield rotated.rot90(quarter, (-2, -1))

    @torch.no_grad()
    def build_bank(self, paths, size, recipe, rng):
        device = next(self.encoder.parameters()).device
        generator = torch.Generator().manual_seed(rng.getrandbits(63))
        priorities = torch.empty(0)
        bank = None
        for path in paths:
            for _, tile in tiles(path, size, recipe["overlap"], mode=recipe["inputMode"], sample_rng=rng):
                image = torch.from_numpy(tile).to(device).unsqueeze(0)
                for view in self.views(image, len(paths) <= 16):
                    tokens = self.patches(view)[0]
                    features = F.normalize(tokens, dim=-1).cpu()
                    keys = torch.rand(len(features), generator=generator)
                    priorities = torch.cat((priorities, keys))
                    bank = features if bank is None else torch.cat((bank, features))
                    if len(bank) > 3072:
                        priorities, keep = priorities.topk(3072)
                        bank = bank[keep]
        self.bank = bank.to(device)

    def forward(self, batch):
        tokens = self.patches(batch)
        distance = (1 - (F.normalize(tokens, dim=-1) @ self.bank.T).amax(-1)).clamp_min(0)
        distance = distance * self.foreground(tokens)
        grid = distance.reshape(-1, 1, 32, 32)
        return F.interpolate(grid, size=batch.shape[-2:], mode="bilinear", align_corners=False)
