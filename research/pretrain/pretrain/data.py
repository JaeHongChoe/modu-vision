"""Source-mixing sampler with per-group caps, multi-crop dataset, and loader construction.

Determinism: the epoch's global order depends only on (seed, epoch, manifest); every sample's
augmentation randomness comes from ``numpy.random.default_rng([seed, epoch, position])``.
Neither depends on the number of loader workers or GPUs, so a run resumed at any step, with
any worker count, reads the same images with the same crops.
"""
from __future__ import annotations

import io
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageFilter

from .manifest import Manifest

MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)
Image.MAX_IMAGE_PIXELS = 400_000_000


_EXIF_TRANSPOSE = {
    2: Image.Transpose.FLIP_LEFT_RIGHT, 3: Image.Transpose.ROTATE_180,
    4: Image.Transpose.FLIP_TOP_BOTTOM, 5: Image.Transpose.TRANSPOSE,
    6: Image.Transpose.ROTATE_270, 7: Image.Transpose.TRANSVERSE, 8: Image.Transpose.ROTATE_90,
}


def oriented_rgb(image: Image.Image) -> Image.Image:
    """Read oriented pixels without re-encoding potentially malformed metadata."""
    image.load()
    method = _EXIF_TRANSPOSE.get(image.getexif().get(274))
    pixels = image if method is None else image.transpose(method)
    rgb = pixels.convert("RGB")
    rgb.info.pop("exif", None)
    return rgb


# --------------------------------------------------------------------------- sampler
class MixtureSampler:
    """Chooses an epoch's images: sources mixed by weight, at most ``cap`` images per group per pass."""

    def __init__(self, sources: np.ndarray, groups: np.ndarray, source_names: list[str], weights: dict[str, float],
                 default_weight: float = 1.0, cap: int = 0, epoch_images: int | None = None, seed: int = 0,
                 shards: np.ndarray | None = None, offsets: np.ndarray | None = None, locality: int = 0):
        self.sources = np.asarray(sources)
        self.groups = np.asarray(groups)
        self.names = list(source_names)
        self.weights = np.array([float(weights.get(n, default_weight)) for n in self.names])
        self.cap = int(cap or 0)
        self.epoch_images = int(epoch_images or len(self.sources))
        self.seed = int(seed)
        self.shards = shards
        self.offsets = offsets
        self.locality = int(locality or 0)
        self._cache: dict[int, np.ndarray] = {}
        self.last_stats: dict = {}

    def targets(self) -> np.ndarray:
        present = np.array([(self.sources == s).any() for s in range(len(self.names))])
        weights = np.where(present, self.weights, 0.0)
        if weights.sum() <= 0:
            raise ValueError("no source has a positive weight")
        raw = self.epoch_images * weights / weights.sum()
        out = np.floor(raw).astype(np.int64)
        # largest remainders get the leftover images so the total is exact
        for i in np.argsort(-(raw - out), kind="stable")[: self.epoch_images - out.sum()]:
            out[i] += 1
        return out

    def _pool(self, rows: np.ndarray, rng: np.random.Generator) -> np.ndarray:
        """Rows of one source, at most ``cap`` per group, random which ones."""
        if not self.cap:
            return rows
        keys = rng.random(len(rows))
        order = np.lexsort((keys, self.groups[rows]))
        sorted_groups = self.groups[rows][order]
        starts = np.r_[0, np.flatnonzero(np.diff(sorted_groups)) + 1]
        rank = np.arange(len(rows)) - np.repeat(starts, np.diff(np.r_[starts, len(rows)]))
        return rows[order[rank < self.cap]]

    def order(self, epoch: int) -> np.ndarray:
        if epoch in self._cache:
            return self._cache[epoch]
        rng = np.random.default_rng([self.seed, epoch, 7])
        chosen, stats = [], {}
        for source, target in enumerate(self.targets()):
            rows = np.flatnonzero(self.sources == source)
            if target == 0 or len(rows) == 0:
                continue
            parts, need, passes = [], int(target), 0
            while need > 0:
                pool = self._pool(rows, rng)
                take = min(need, len(pool))
                parts.append(rng.choice(pool, take, replace=False) if take < len(pool) else rng.permutation(pool))
                need -= take
                passes += 1
            picked = np.concatenate(parts)
            chosen.append(picked)
            stats[self.names[source]] = {"images": int(len(picked)), "distinct": int(len(np.unique(picked))),
                                         "passes": passes}
        selection = np.concatenate(chosen)
        if self.locality and self.shards is not None:
            selection = self._shard_order(selection, rng)
        else:
            selection = rng.permutation(selection)
        self._cache = {epoch: selection}
        self.last_stats = {"epoch": epoch, "by_source": stats}
        return selection

    def _shard_order(self, selection: np.ndarray, rng: np.random.Generator) -> np.ndarray:
        """Read a window of ``locality`` shards at a time; each shard forward by offset, shards interleaved."""
        shard_of = self.shards[selection]
        shard_ids = rng.permutation(np.unique(shard_of))
        out = []
        for start in range(0, len(shard_ids), self.locality):
            window = shard_ids[start:start + self.locality]
            members = [selection[shard_of == s] for s in window]
            members = [m[np.argsort(self.offsets[m], kind="stable")] for m in members]
            labels = np.repeat(np.arange(len(window)), [len(m) for m in members])
            rng.shuffle(labels)
            merged = np.empty(len(labels), dtype=selection.dtype)
            merged[np.argsort(labels, kind="stable")] = np.concatenate(members)
            out.append(merged)
        return np.concatenate(out)


class RankBatches(torch.utils.data.Sampler):
    """Batches of (epoch, position, row) for one rank, starting at a given micro-batch."""

    def __init__(self, sampler: MixtureSampler, epoch: int, batch: int, rank: int, world: int, start: int = 0):
        self.sampler, self.epoch, self.batch, self.rank, self.world, self.start = sampler, epoch, batch, rank, world, start

    def steps(self) -> int:
        return len(self.sampler.order(self.epoch)) // (self.batch * self.world)

    def __len__(self) -> int:
        return max(0, self.steps() - self.start)

    def __iter__(self):
        order = self.sampler.order(self.epoch)
        span = self.batch * self.world
        for step in range(self.start, self.steps()):
            first = step * span + self.rank * self.batch
            yield [(self.epoch, p, int(order[p])) for p in range(first, first + self.batch)]


# --------------------------------------------------------------------------- crops
def sample_box(rng, width: int, height: int, out: int, scale, max_downscale: float, mode: str):
    """Crop box (x0, y0, x1, y1) in stored pixels."""
    if mode == "tile":
        w, h = min(out, width), min(out, height)
    else:
        area = rng.uniform(*scale) * width * height
        ratio = math.exp(rng.uniform(math.log(3 / 4), math.log(4 / 3)))
        w, h = math.sqrt(area * ratio), math.sqrt(area / ratio)
        if mode == "capped":
            limit = max_downscale * out
            w, h = min(w, limit), min(h, limit)
        w, h = max(1.0, min(w, width)), max(1.0, min(h, height))
    x0 = rng.uniform(0, width - w)
    y0 = rng.uniform(0, height - h)
    return (x0, y0, x0 + w, y0 + h)


def patch_targets(boxes, crop, out: int, patch: int, scale_xy) -> np.ndarray:
    """Per-patch defect flag for one crop: 1 = a box overlaps the patch, 0 = none, -1 = unknown."""
    grid = out // patch
    if boxes is None:
        return np.full((grid, grid), -1, np.float32)
    target = np.zeros((grid, grid), np.float32)
    x0, y0, x1, y1 = crop
    sx, sy = out / (x1 - x0), out / (y1 - y0)
    for bx0, by0, bx1, by1 in boxes:
        # boxes are in original pixels; scale_xy maps them to stored pixels
        bx0, bx1 = bx0 * scale_xy[0], bx1 * scale_xy[0]
        by0, by1 = by0 * scale_xy[1], by1 * scale_xy[1]
        u0, u1 = (bx0 - x0) * sx / patch, (bx1 - x0) * sx / patch
        v0, v1 = (by0 - y0) * sy / patch, (by1 - y0) * sy / patch
        if u1 <= 0 or v1 <= 0 or u0 >= grid or v0 >= grid:
            continue
        target[max(0, int(v0)):min(grid, math.ceil(v1)), max(0, int(u0)):min(grid, math.ceil(u1))] = 1
    return target


def augment(rng, image: Image.Image, crop, out: int, cfg: dict, blur: bool):
    pixels = image.resize((out, out), Image.Resampling.BICUBIC, box=crop)
    if blur and rng.random() < cfg["blur_p"]:
        pixels = pixels.filter(ImageFilter.GaussianBlur(radius=float(rng.uniform(0.1, 2.0))))
    array = np.asarray(pixels, dtype=np.float32) / 255.0
    jitter = cfg["colour_jitter"]
    if jitter:
        array = array * rng.uniform(1 - jitter, 1 + jitter)                       # brightness
        mean = array.mean()
        array = (array - mean) * rng.uniform(1 - jitter, 1 + jitter) + mean     # contrast
        grey = array.mean(axis=2, keepdims=True)
        array = (array - grey) * rng.uniform(1 - jitter, 1 + jitter) + grey     # saturation
    if rng.random() < cfg["grayscale_p"]:
        array = np.repeat(array.mean(axis=2, keepdims=True), 3, axis=2)
    array = (np.clip(array, 0, 1) - MEAN) / STD
    return array.transpose(2, 0, 1)


def geometry(rng, cfg: dict):
    return (bool(cfg["flip"] and rng.random() < 0.5), bool(cfg["flip"] and rng.random() < 0.5),
            int(rng.integers(4)) if cfg["rot90"] else 0)


def apply_geometry(array: np.ndarray, flips) -> np.ndarray:
    """Apply flips and 90-degree rotations to the last two axes."""
    horizontal, vertical, turns = flips
    if horizontal:
        array = array[..., ::-1]
    if vertical:
        array = array[..., ::-1, :]
    if turns:
        array = np.rot90(array, turns, axes=(-2, -1))
    return np.ascontiguousarray(array)


def random_mask(rng, grid: int, ratio) -> np.ndarray:
    count = int(round(rng.uniform(*ratio) * grid * grid))
    mask = np.zeros(grid * grid, bool)
    mask[rng.choice(grid * grid, count, replace=False)] = True
    return mask


# --------------------------------------------------------------------------- dataset
class PackedStrings:
    """Strings in one bytes buffer so forked loader workers do not copy millions of Python objects."""

    def __init__(self, values: list[str]):
        encoded = [v.encode() for v in values]
        self.offsets = np.cumsum([0] + [len(e) for e in encoded]).astype(np.int64)
        self.buffer = np.frombuffer(b"".join(encoded), dtype=np.uint8) if encoded else np.zeros(0, np.uint8)

    def __getitem__(self, i: int) -> str:
        return self.buffer[self.offsets[i]:self.offsets[i + 1]].tobytes().decode()

    def __len__(self) -> int:
        return len(self.offsets) - 1


@dataclass
class ImageSource:
    """Reads one row's bytes from shards or loose files and reports the size scale of its boxes."""
    store: object = None
    location: dict | None = None
    paths: PackedStrings | None = None
    sources: np.ndarray | None = None
    source_names: list | None = None
    roots: dict | None = None
    original: np.ndarray | None = None   # (N, 2) original size from the manifest

    def read(self, row: int) -> tuple[Image.Image, tuple[float, float]]:
        if self.store is not None:
            shard = int(self.location["shard"][row])
            if shard < 0:
                raise KeyError(f"row {row} is not in the shards")
            data = self.store.read(shard, int(self.location["offset"][row]), int(self.location["size"][row]))
            original = (self.location["width"][row], self.location["height"][row])
        else:
            name = self.source_names[int(self.sources[row])]
            root = self.roots.get(name, self.roots.get("*"))
            data = (Path(root) / self.paths[row]).read_bytes()
            original = tuple(self.original[row]) if self.original is not None else (0, 0)
        image = Image.open(io.BytesIO(data))
        image = oriented_rgb(image)
        width, height = image.size
        scale = (width / original[0] if original[0] else 1.0, height / original[1] if original[1] else 1.0)
        return image, scale


class MultiCropDataset(torch.utils.data.Dataset):
    def __init__(self, manifest: Manifest, reader: ImageSource, crops: dict, objective: dict, patch: int, seed: int,
                 label_tasks=(), use_masks: bool = True, use_dense: bool = False):
        self.reader = reader
        self.cfg = crops
        self.objective = objective
        self.patch = patch
        self.seed = seed
        self.labels = {task: manifest.labels[task] for task in label_tasks}
        self.boxes = manifest.boxes if use_dense else None
        self.use_masks = use_masks

    def __len__(self):
        return len(self.reader.location["shard"]) if self.reader.store is not None else len(self.reader.paths)

    def __getitem__(self, key):
        epoch, position, row = key
        rng = np.random.default_rng([self.seed, epoch, position])
        image, scale = self.reader.read(row)
        width, height = image.size
        cfg = self.cfg
        out = {"row": row, "position": position}
        globals_, masks, dense = [], [], []
        fine_targets = {stride: [] for stride in cfg.get("dense_strides", [])}
        grid = cfg["global_size"] // self.patch
        for i in range(cfg["global_count"]):
            mode = cfg["mode"]
            if mode == "capped_tile":
                mode = "capped" if i % 2 == 0 else "tile"
            crop = sample_box(rng, width, height, cfg["global_size"], cfg["global_scale"], cfg["max_downscale"],
                              mode)
            flips = geometry(rng, cfg)
            globals_.append(apply_geometry(augment(rng, image, crop, cfg["global_size"], cfg, blur=i == 0), flips))
            if self.boxes is not None:
                dense.append(apply_geometry(patch_targets(self.boxes[row], crop, cfg["global_size"], self.patch,
                                                          scale), flips).reshape(-1))
                for stride, values in fine_targets.items():
                    targets = patch_targets(self.boxes[row], crop, cfg["global_size"], stride, scale)
                    values.append(apply_geometry(targets, flips).reshape(-1))
            if self.use_masks and rng.random() < self.objective["mask_probability"]:
                masks.append(random_mask(rng, grid, self.objective["mask_ratio"]))
            else:
                masks.append(np.zeros(grid * grid, bool))
        out["global"] = torch.from_numpy(np.stack(globals_))
        out["mask"] = torch.from_numpy(np.stack(masks))
        if dense:
            out["dense"] = torch.from_numpy(np.stack(dense))
            for stride, values in fine_targets.items():
                out[f"dense{stride}"] = torch.from_numpy(np.stack(values))
        if cfg["local_count"]:
            local = []
            local_mode = "whole" if cfg["mode"] == "whole" else "capped"
            for _ in range(cfg["local_count"]):
                crop = sample_box(rng, width, height, cfg["local_size"], cfg["local_scale"], cfg["max_downscale"],
                                  local_mode)
                local.append(apply_geometry(augment(rng, image, crop, cfg["local_size"], cfg, blur=True),
                                            geometry(rng, cfg)))
            out["local"] = torch.from_numpy(np.stack(local))
        for task, codes in self.labels.items():
            out[task] = int(codes[row])
        return out


def collate(items: list[dict]) -> dict:
    out = {}
    for key in items[0]:
        values = [item[key] for item in items]
        out[key] = torch.stack(values) if torch.is_tensor(values[0]) else torch.tensor(values)
    return out


def build_reader(manifest: Manifest, data_cfg: dict, roots: dict | None = None) -> ImageSource:
    if data_cfg.get("shard_index"):
        from .shards import ShardStore
        store = ShardStore(data_cfg["shard_index"])
        location = store.locate(manifest.ids)
        missing = int((location["shard"] < 0).sum())
        if missing:
            raise ValueError(f"{missing} selected rows are not in the shards (missing, broken, or not packed)")
        return ImageSource(store=store, location=location)
    roots = roots or {"*": data_cfg["image_root"]}
    return ImageSource(paths=PackedStrings(manifest.paths), sources=manifest.source, source_names=manifest.source_names,
                       roots=roots, original=manifest.size)


def build_sampler(manifest: Manifest, data_cfg: dict, seed: int, reader: ImageSource | None = None) -> MixtureSampler:
    shards = offsets = None
    if reader is not None and reader.store is not None:
        shards, offsets = reader.location["shard"], reader.location["offset"]
    return MixtureSampler(manifest.source, manifest.group, manifest.source_names, data_cfg["source_weights"],
                          data_cfg["default_weight"], data_cfg["group_cap"], data_cfg["epoch_images"], seed,
                          shards, offsets, data_cfg["locality_shards"])


def loader(dataset, batches: RankBatches, workers: int, prefetch: int = 2, pin: bool = False):
    generator = torch.Generator()
    generator.manual_seed(0)  # keeps DataLoader from drawing on the global RNG (exact resume)
    return torch.utils.data.DataLoader(dataset, batch_sampler=batches, num_workers=workers, collate_fn=collate,
                                       pin_memory=pin, persistent_workers=False, generator=generator,
                                       prefetch_factor=prefetch if workers else None)
