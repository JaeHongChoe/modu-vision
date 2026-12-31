"""Train a compact residual restoration CNN on aligned RGB photo pairs."""

import json
import os
from pathlib import Path
import sys
import threading

import cv2
import numpy as np
from PIL import Image, ImageOps

from .enhancement_convert import export
from .enhancement_portable import check_size, tiled
from .native_threads import allowed_threads

DEGRADATION_VERSION = "blur-gaussian_noise-low_light-area_downscale-v1"


def load_rgb(path):
    with Image.open(path) as im:
        check_size(im.height, im.width)
        return np.asarray(ImageOps.exif_transpose(im).convert("RGB"))


def degrade(high, settings, seed):
    rng = np.random.default_rng(seed)
    value = high.astype(np.float32)
    h, w = value.shape[:2]
    if settings["blurSigma"]:
        value = cv2.GaussianBlur(value, (0, 0), settings["blurSigma"])
    factor = settings["downscale"]
    if factor > 1:
        value = cv2.resize(value, (max(1, w // factor), max(1, h // factor)), interpolation=cv2.INTER_AREA)
        value = cv2.resize(value, (w, h), interpolation=cv2.INTER_CUBIC)
    value *= settings["light"]
    if settings["noiseSigma"]:
        value += rng.normal(0, settings["noiseSigma"], value.shape).astype(np.float32)
    return np.rint(np.clip(value, 0, 255)).astype(np.uint8)


def scores(image, truth):
    a, b = image.astype(np.float32), truth.astype(np.float32)
    mse = np.mean((a - b)**2)
    blur = lambda x: cv2.GaussianBlur(x, (11, 11), 1.5)
    ma, mb = blur(a), blur(b)
    va, vb = np.maximum(blur(a*a) - ma*ma, 0), np.maximum(blur(b*b) - mb*mb, 0)
    covariance = blur(a*b) - ma*mb
    c1, c2 = 6.5025, 58.5225
    ssim = np.mean(((2*ma*mb + c1) * (2*covariance + c2)) /
                   ((ma*ma + mb*mb + c1) * (va + vb + c2)))
    sharpness = cv2.Laplacian(cv2.cvtColor(image, cv2.COLOR_RGB2GRAY), cv2.CV_32F).var()
    return dict(psnrDb=float(-10*np.log10(max(mse / 255**2, 1e-10))), ssim=float(ssim),
                laplacianVariance=float(sharpness))


def pair(row, settings):
    high = load_rgb(row["high"])
    low = load_rgb(row["low"]) if row["low"] else degrade(high, settings, row["seed"])
    if low.shape != high.shape:
        raise ValueError("입력과 목표 사진의 방향과 크기는 같아야 합니다.")
    return low, high


def train(manifest, device="cpu"):
    import onnxruntime as ort
    import torch
    from torch import nn

    class Residual(nn.Module):
        def __init__(self):
            super().__init__()
            self.layers = nn.Sequential(nn.Conv2d(3, 32, 3, padding=1), nn.ReLU(),
                                        nn.Conv2d(32, 32, 3, padding=1), nn.ReLU(),
                                        nn.Conv2d(32, 32, 3, padding=1), nn.ReLU(),
                                        nn.Conv2d(32, 3, 3, padding=1))
            nn.init.zeros_(self.layers[-1].weight)
            nn.init.zeros_(self.layers[-1].bias)

        def forward(self, image):
            return (image + self.layers(image)).clamp(0, 1)

    settings = json.loads(manifest.read_text(encoding="utf-8"))
    opts, rows = settings["options"], settings["pairs"]
    torch.manual_seed(opts["seed"])
    torch.set_num_threads(allowed_threads(4))
    if device != "cpu" and torch.cuda.device_count() != 1:
        raise RuntimeError("화질 개선 학습에는 GPU 한 개만 노출하십시오.")
    rng = np.random.default_rng(opts["seed"])
    model = Residual().to(device)
    optim = torch.optim.Adam(model.parameters(), lr=opts["learningRate"])
    train_rows = [row for row in rows if row["split"] == "train"]

    def batch(image, picks):
        return torch.from_numpy(np.stack([image[y:y+h, x:x+w].transpose(2, 0, 1)
                                          for y, x, h, w in picks])).to(device).float() / 255

    root = manifest.parent
    for epoch in range(1, opts["epochs"] + 1):
        for i in rng.permutation(len(train_rows)):
            low, high = pair(train_rows[i], opts.get("degradation"))
            h, w = min(64, high.shape[0]), min(64, high.shape[1])
            picks = [(rng.integers(high.shape[0]-h+1), rng.integers(high.shape[1]-w+1), h, w)
                     for _ in range(8)]
            optim.zero_grad()
            loss = nn.functional.l1_loss(model(batch(low, picks)), batch(high, picks))
            loss.backward()
            optim.step()

        progress = root / "epoch.tmp"
        progress.write_text(str(epoch), encoding="utf-8")
        progress.replace(root / "epoch.txt")

    graph = root / "enhancement.onnx"
    export(model, graph)
    options = ort.SessionOptions()
    options.intra_op_num_threads = allowed_threads(4)
    runtime = ort.InferenceSession(str(graph), options, providers=["CPUExecutionProvider"])
    results = []
    for row in rows:
        if row["split"] != "train":
            low, high = pair(row, opts.get("degradation"))
            restored = tiled(low, runtime, 1)
            results.append(dict(split=row["split"], highPhotoId=row["highPhotoId"],
                                lowPhotoId=row["lowPhotoId"], highName=row.get("highName"),
                                lowName=row.get("lowName"), before=scores(low, high),
                                after=scores(restored, high)))
    (root / "evaluations.json").write_text(json.dumps(results, allow_nan=False), encoding="utf-8")


if __name__ == "__main__":
    def stop_on_owner_exit():
        os.read(0, 1)
        os._exit(1)

    if "--owned" in sys.argv:
        threading.Thread(target=stop_on_owner_exit, daemon=True).start()
    train(Path(sys.argv[1]), sys.argv[2])
