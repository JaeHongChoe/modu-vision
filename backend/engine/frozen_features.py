"""Supervised whole-photo features from locally admitted weights."""
import os
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps
import torch
from torch import nn
from torch.nn import functional as F
import timm

from anomalib_recipes import verify_weights
from dense_backbones import BACKBONES, WIDE_RESNET

WEIGHTS = {
    **{key.removeprefix("patch_"): spec for key, spec in BACKBONES.items()
       if key != "patch_dinov2_b"},
    "wide_resnet50_2": WIDE_RESNET,
}
MEAN = [.485, .456, .406]
STD = [.229, .224, .225]


class Features(nn.Module):
    def __init__(self, key):
        super().__init__()
        name, filename, sha = WEIGHTS[key]
        path = verify_weights(Path(os.environ["MODU_ANOMALY_WEIGHTS"]).with_name(filename), sha)
        self.vit = key == "dinov2_s"
        args = dict(img_size=252, num_classes=0) if self.vit else dict(features_only=True, out_indices=(2, 3, 4))
        self.network = timm.create_model(name, pretrained=True, pretrained_cfg_overlay={"file": str(path)}, **args)

    def forward(self, x):
        if self.vit:
            x = F.interpolate(x, (252, 252), mode="bilinear", align_corners=False)
            tokens = self.network.forward_features(x)[:, self.network.num_prefix_tokens:]
            maps = (tokens.transpose(1, 2).reshape(x.size(0), -1, 18, 18),)
        else:
            maps = self.network(x)
        return torch.cat([pool(m, 2).flatten(1) for m in maps for pool in
                          (F.adaptive_avg_pool2d, F.adaptive_max_pool2d)], dim=1)


@torch.inference_mode()
def extract(model, paths, device):
    # Keep the image buffers independent of the number of photos. Retaining each batch's
    # NumPy view of a Torch allocation can pin much larger temporary CPU heap regions.
    images = np.empty((8, 3, 256, 256), dtype=np.float32)
    mean, std = np.float32(MEAN), np.float32(STD)
    features = None
    for offset in range(0, len(paths), len(images)):
        batch = paths[offset:offset + len(images)]
        for index, path in enumerate(batch):
            with Image.open(path) as image:
                # Upright, as evaluation and inspection read the photo.
                resized = ImageOps.exif_transpose(image).convert("RGB").resize((256, 256), Image.Resampling.BILINEAR)
                pixels = np.asarray(resized, dtype=np.float32) / 255
            images[index] = ((pixels - mean) / std).transpose(2, 0, 1)
        values = model(torch.from_numpy(images[:len(batch)]).to(device)).cpu().numpy()
        if features is None:
            features = np.empty((len(paths), values.shape[1]), dtype=values.dtype)
        features[offset:offset + len(batch)] = values
    return features
