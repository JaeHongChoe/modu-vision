"""Extract and cache frozen image representations. Run only on the data host."""
import argparse
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import time
import urllib.request

import numpy as np
from PIL import Image, ImageOps
import torch
from torch import nn
from torchvision import models


DINO_REVISION = "7764ea0f912e53c92e82eb78a2a1631e92725fc8"
DINO_ROOT = "https://dl.fbaipublicfiles.com/dinov2"
CONVNEXT_URL = "https://dl.fbaipublicfiles.com/convnext/convnext_tiny_1k_224_ema.pth"
CNN = {
    "resnet18": models.ResNet18_Weights.DEFAULT,
    "resnet50": models.ResNet50_Weights.DEFAULT,
    "wide_resnet50_2": models.Wide_ResNet50_2_Weights.DEFAULT,
}
DINO = {"dinov2_vits14_reg": "dinov2_vits14", "dinov2_vitb14_reg": "dinov2_vitb14"}
MODELS = (*CNN, *DINO, "convnext_tiny")


def download(url, cache):
    file = cache / url.rsplit("/", 1)[-1]
    if not file.exists():
        temporary = file.with_suffix(f".{os.getpid()}.partial")
        try:
            urllib.request.urlretrieve(url, temporary)
            temporary.replace(file)
        finally:
            temporary.unlink(missing_ok=True)
    with file.open("rb") as stream:
        sha = hashlib.file_digest(stream, "sha256").hexdigest()
    if url.startswith("https://download.pytorch.org/") and not sha.startswith(file.stem.rsplit("-", 1)[-1]):
        raise ValueError("Torchvision checkpoint does not match its published hash prefix")
    return file, {"url": url, "sha256": sha}


def load_model(name, args):
    if name in CNN:
        model = getattr(models, name)(weights=None)
        url = CNN[name].url
    elif name in DINO:
        if not args.dinov2_source:
            raise ValueError("Supply --dinov2-source for DINOv2")
        base = DINO[name]
        url = f"{DINO_ROOT}/{base}/{base}_reg4_pretrain.pth"
        model = torch.hub.load(str(args.dinov2_source), name, source="local", pretrained=False)
    else:
        import timm
        from timm.models.convnext import checkpoint_filter_fn

        model = timm.create_model(name, pretrained=False)
        file, provenance = download(CONVNEXT_URL, args.weights)
        weights = torch.load(file, map_location="cpu", weights_only=True)
        model.load_state_dict(checkpoint_filter_fn(weights, model))
        return model.eval().requires_grad_(False), provenance
    file, provenance = download(url, args.weights)
    model.load_state_dict(torch.load(file, map_location="cpu", weights_only=True))
    if name in DINO:
        provenance["architecture_commit"] = DINO_REVISION
    return model.eval().requires_grad_(False), provenance


class Encoder(nn.Module):
    def __init__(self, name, model):
        super().__init__()
        self.name = name
        self.model = model

    def forward(self, inputs):
        model = self.model
        if self.name in DINO:
            tokens = model.forward_features(inputs)
            whole = tokens["x_norm_clstoken"]
            local = tokens["x_norm_patchtokens"]
        elif self.name in CNN:
            x = model.maxpool(model.relu(model.bn1(model.conv1(inputs))))
            x = model.layer2(model.layer1(x))
            local_map = model.layer3(x)
            whole = model.avgpool(model.layer4(local_map)).flatten(1)
            local = local_map.flatten(2).transpose(1, 2)
        else:
            x = model.stem(inputs)
            local_map = model.stages[:3](x)
            whole = model.forward_head(model.norm_pre(model.stages[3](local_map)), pre_logits=True)
            local = local_map.flatten(2).transpose(1, 2)
        local = local.float()
        return whole.float(), local.mean(dim=1), local.amax(dim=1)


def starts(length, edge, stride):
    last = max(0, length - edge)
    count = math.ceil(last / stride)
    return [round(index * last / count) for index in range(count + 1)] if count else [0]


class Photos(torch.utils.data.Dataset):
    def __init__(self, paths, root, mode, edge, overlap):
        self.paths, self.root, self.mode, self.edge = paths, root, mode, edge
        self.stride = max(1, round(edge * (1 - overlap)))

    def __len__(self):
        return len(self.paths)

    def __getitem__(self, row):
        try:
            with Image.open(self.root / self.paths[row]) as source:
                image = ImageOps.exif_transpose(source).convert("RGB")
            width, height = image.size
            if self.mode == "tiles":
                edge = self.edge
                crops = [
                    image.crop((x, y, x + edge, y + edge))
                    for y in starts(height, edge, self.stride)
                    for x in starts(width, edge, self.stride)
                ]
            else:
                crops = [image.resize((self.edge, self.edge), Image.Resampling.BICUBIC)]
            return row, (width, height), np.stack(crops)
        except (OSError, ValueError, Image.DecompressionBombError):
            return row, (0, 0), None


def collate(rows):
    return rows


def aggregate(values):
    values = np.asarray(values)
    if not len(values):
        return None
    return dict(zip(("min", "p10", "median", "p90", "max"),
                    np.percentile(values, [0, 10, 50, 90, 100]).tolist()))


def pool_photos(arrays, features, valid, n, tiled):
    offsets = np.cumsum([0] + [len(crops) for _, crops in valid])
    for name, pieces in zip(("global", "patch_mean", "patch_max"), features):
        values = np.concatenate(pieces)
        for method in ("mean", "max") if tiled else ("mean",):
            key = f"{name}_tile_{method}" if tiled else name
            if key not in arrays:
                arrays[key] = np.full((n, values.shape[1]), np.nan, dtype=np.float32)
            for index, (row, _) in enumerate(valid):
                chunk = values[offsets[index]:offsets[index + 1]]
                arrays[key][row] = getattr(chunk, method)(axis=0)


@torch.inference_mode()
def measure(encoders, data, args, device, gpu):
    batches = torch.utils.data.DataLoader(
        data, batch_size=args.photo_batch if gpu else 1,
        num_workers=args.workers if gpu else 0, collate_fn=collate,
    )
    mean = torch.tensor([0.485, 0.456, 0.406], device=device)[None, :, None, None]
    std = torch.tensor([0.229, 0.224, 0.225], device=device)[None, :, None, None]
    n = len(data)
    sizes = np.zeros((n, 2), dtype=np.int32)
    counts = np.zeros(n, dtype=np.int32)
    arrays = {name: {} for name in encoders}
    elapsed = {name: 0.0 for name in encoders}
    for number, rows in enumerate(batches):
        tick = time.perf_counter()
        valid = [(row, crops) for row, size, crops in rows if crops is not None]
        if not valid:
            continue
        for row, size, crops in rows:
            sizes[row] = size
            counts[row] = len(crops) if crops is not None else 0
        combined = np.concatenate([crops for _, crops in valid])
        shared = time.perf_counter() - tick
        features = {name: [[], [], []] for name in encoders}
        batch_size = args.tensor_batch if gpu else min(8, args.tensor_batch)
        for offset in range(0, len(combined), batch_size):
            tick = time.perf_counter()
            block = combined[offset:offset + batch_size]
            inputs = torch.from_numpy(block).to(device=device, dtype=torch.float32)
            inputs = (inputs.permute(0, 3, 1, 2).div_(255) - mean) / std
            if gpu:
                torch.cuda.synchronize(device)
            shared += time.perf_counter() - tick
            for name, encoder in encoders.items():
                tick = time.perf_counter()
                with torch.autocast("cuda", dtype=torch.bfloat16, enabled=gpu and not args.fp32):
                    output = encoder(inputs)
                for target, value in zip(features[name], output):
                    target.append(value.cpu().numpy())
                elapsed[name] += time.perf_counter() - tick
        for name in encoders:
            elapsed[name] += shared
            if gpu:
                pool_photos(arrays[name], features[name], valid, n, data.mode == "tiles")
        if gpu and (number + 1) % 100 == 0:
            print(f"{min((number + 1) * args.photo_batch, n)}/{n} photos", flush=True)
    valid = counts > 0
    widths, heights = sizes[valid].T
    count = int(valid.sum())
    if not count:
        raise ValueError("No decodable photos")
    stats = {
        "photos": count, "decode_failures": int(n - count),
        "width": aggregate(widths), "height": aggregate(heights),
        "width_over_height": aggregate(widths / heights), "tiles": aggregate(counts[valid]),
    }
    return arrays, {name: {**stats, "forward_pipeline_ms_per_photo": duration * 1000 / count}
                    for name, duration in elapsed.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("manifest", "images", "weights", "cache"):
        parser.add_argument(f"--{name}", required=True, type=Path)
    parser.add_argument("--dinov2-source", type=Path)
    parser.add_argument("--models", nargs="+", choices=MODELS, default=MODELS)
    parser.add_argument("--modes", nargs="+", choices=("224", "large", "tiles"),
                        default=("224", "large", "tiles"))
    parser.add_argument("--path-column", default="path")
    parser.add_argument("--device", default="cuda:0")
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--cpu-sample", type=int, default=24)
    parser.add_argument("--photo-batch", type=int, default=12)
    parser.add_argument("--tensor-batch", type=int, default=48)
    parser.add_argument("--tile-overlap", type=float, default=0.125)
    parser.add_argument("--fp32", action="store_true")
    parser.add_argument("--reuse-extractor-sha256", action="append", default=[],
                        help="Accept the named SHA-256 of a verified equivalent cache producer")
    args = parser.parse_args()
    args.weights.mkdir(parents=True, exist_ok=True)
    args.cache.mkdir(parents=True, exist_ok=True)
    torch.set_num_threads(args.threads)
    torch.set_num_interop_threads(1)
    if args.cpu_sample < 1 or not 0 <= args.tile_overlap < 1:
        parser.error("Positive CPU sample size and overlap in [0, 1) required")
    device = torch.device(args.device)
    if device.type != "cuda" or torch.cuda.device_count() != 1:
        parser.error("Expose exactly one GPU with CUDA_VISIBLE_DEVICES")
    with args.manifest.open(newline="", encoding="utf-8") as stream:
        paths = [row[args.path_column] for row in csv.DictReader(stream, delimiter="\t")]
    if not paths or len(set(paths)) != len(paths):
        parser.error("Nonempty manifest with unique paths required")
    for path in paths:
        relative = Path(path)
        if relative.is_absolute() or ".." in relative.parts:
            parser.error("Manifest paths must be relative to --images")
    digest = hashlib.sha256(args.manifest.read_bytes()).hexdigest()
    sample = np.random.default_rng(2026).choice(len(paths), min(args.cpu_sample, len(paths)), replace=False)
    encoders, sources = {}, {}
    for name in args.models:
        model, sources[name] = load_model(name, args)
        encoders[name] = Encoder(name, model)
    extractor = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    for mode in args.modes:
        plans = {}
        for name in encoders:
            edge = 224 if mode == "224" else 518 if name in DINO else 512
            base = args.cache / f"{name}-{mode}"
            metadata = base.with_suffix(".json")
            feature_path = base.with_suffix(".npz")
            settings = {
                "manifest_sha256": digest, "model": name, "mode": mode, "edge": edge,
                "tile_overlap": args.tile_overlap, "precision": "fp32" if args.fp32 else "bf16",
                "weights": sources[name], "torch": str(torch.__version__),
                "extractor_sha256": extractor,
                "photo_batch": args.photo_batch, "tensor_batch": args.tensor_batch,
                "threads": args.threads, "cpu_sample": args.cpu_sample,
            }
            if metadata.exists() and feature_path.exists():
                saved = json.loads(metadata.read_text(encoding="utf-8"))["settings"]
                if saved.get("extractor_sha256") in args.reuse_extractor_sha256:
                    saved["extractor_sha256"] = extractor
                if saved == settings:
                    print(f"cache hit: {name} {mode}", flush=True)
                    continue
                raise ValueError("Feature cache settings differ. Supply a fresh --cache directory.")
            plans.setdefault(edge, {})[name] = (base, settings)
        for edge, models_at_edge in plans.items():
            print(f"{mode} {edge}: " + ", ".join(models_at_edge), flush=True)
            batch_models = {name: encoders[name].to(device) for name in models_at_edge}
            arrays, gpu = measure(batch_models, Photos(paths, args.images, mode, edge, args.tile_overlap),
                                  args, device, gpu=True)
            for name, (base, settings) in models_at_edge.items():
                encoder = encoders[name].to("cpu")
                _, cpu = measure({name: encoder}, Photos([paths[i] for i in sample], args.images,
                                                         mode, edge, args.tile_overlap), args,
                                 torch.device("cpu"), gpu=False)
                temporary = base.with_suffix(".partial")
                with temporary.open("wb") as stream:
                    np.savez(stream, **arrays.pop(name))
                temporary.replace(base.with_suffix(".npz"))
                record = {"settings": settings, "gpu": gpu[name], "cpu": cpu[name],
                          "gpu_model": torch.cuda.get_device_name(device)}
                temporary.write_text(json.dumps(record, indent=2), encoding="utf-8")
                temporary.replace(base.with_suffix(".json"))
                print(f"cached {name} {mode}: {gpu[name]['photos']} photos", flush=True)


if __name__ == "__main__":
    main()
