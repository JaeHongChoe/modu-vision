"""Shared pixel geometry and candidate merge for M and T."""
import random

from PIL import Image
import torch
from torchvision.ops import batched_nms


def resize(image, length):
    scale = length / max(image.size)
    shape = tuple(max(1, round(side * scale)) for side in image.size)
    return image.resize(shape, Image.Resampling.BICUBIC), scale


def resolutions(seed):
    rng = random.Random(seed)
    while True:
        yield rng.choice((1024, 1536))


def merge(low, high):
    candidates = torch.cat((low, high))
    keep = batched_nms(candidates[:, :4], candidates[:, 5], candidates[:, 4].long(), .5)
    return candidates[keep[:100]]
