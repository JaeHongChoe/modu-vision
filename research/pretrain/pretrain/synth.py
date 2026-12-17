"""Synthetic inspection-like images and a manifest, for tests and CPU smoke runs.

Each image is a textured surface with one drawn "defect" whose kind is the phenomenon label
(scratch, spot, crack) and whose texture family is the material label, so that a probe has
something learnable. Sizes vary to exercise the crop rules.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from . import manifest as manifest_io

PHENOMENA = ("scratch", "spot", "crack")
MATERIALS = ("metal", "ceramic")


def render(rng: np.random.Generator, width: int, height: int, phenomenon: str, material: str):
    base = rng.uniform(80, 170)
    noise = rng.normal(0, 18 if material == "metal" else 6, (height // 4 + 1, width // 4 + 1))
    if material == "metal":
        noise = np.cumsum(noise, axis=1) * 0.15  # brushed streaks
    surface = Image.fromarray(np.clip(base + noise, 0, 255).astype(np.uint8)).resize((width, height))
    surface = surface.filter(ImageFilter.GaussianBlur(1)).convert("RGB")
    draw = ImageDraw.Draw(surface)
    size = int(rng.uniform(0.03, 0.12) * min(width, height)) + 4
    x, y = int(rng.uniform(size, width - size)), int(rng.uniform(size, height - size))
    shade = int(rng.choice([20, 235]))
    if phenomenon == "scratch":
        x1, y1 = x + int(rng.uniform(-3, 3) * size), y + int(rng.uniform(-1, 1) * size)
        draw.line([(x, y), (x1, y1)], fill=(shade,) * 3, width=max(1, size // 10))
        box = [min(x, x1), min(y, y1), max(x, x1) + 1, max(y, y1) + 1]
    elif phenomenon == "spot":
        draw.ellipse([x - size // 2, y - size // 2, x + size // 2, y + size // 2], fill=(shade,) * 3)
        box = [x - size // 2, y - size // 2, x + size // 2 + 1, y + size // 2 + 1]
    else:
        points = [(x, y)]
        for _ in range(6):
            px, py = points[-1]
            points.append((px + int(rng.uniform(-0.5, 0.5) * size), py + int(rng.uniform(0.1, 0.4) * size)))
        draw.line(points, fill=(shade,) * 3, width=max(1, size // 15))
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        box = [min(xs), min(ys), max(xs) + 1, max(ys) + 1]
    box = [float(np.clip(v, 0, width if i % 2 == 0 else height)) for i, v in enumerate(box)]
    return surface, box


def generate(out: str | Path, count: int = 300, seed: int = 0, sources=("synth-a", "synth-b"),
             min_side: int = 160, max_side: int = 640, groups: int = 40) -> Path:
    out = Path(out)
    rng = np.random.default_rng(seed)
    rows = []
    for i in range(count):
        source = sources[i % len(sources)]
        phenomenon = PHENOMENA[int(rng.integers(len(PHENOMENA)))]
        material = MATERIALS[int(rng.integers(len(MATERIALS)))]
        width = int(rng.integers(min_side, max_side))
        height = int(rng.integers(min_side, max_side))
        image, box = render(rng, width, height, phenomenon, material)
        relative = f"{source}/{i:05d}.jpg"
        (out / source).mkdir(parents=True, exist_ok=True)
        image.save(out / relative, quality=92)
        group = f"g{int(rng.integers(groups)):03d}" if i % 7 else f"big{i % 3}"  # a few dominant groups
        split = "dev" if i % 10 == 0 else "probe" if i % 10 == 1 else "train"
        rows.append({"id": f"{source}-{i:05d}", "source": source, "path": relative,
                     "licence": "A" if source.endswith("a") else "P", "group": group, "split": split,
                     "phenomenon": phenomenon if i % 11 else "", "material": material, "width": width,
                     "height": height, "boxes": json.dumps([box]) if i % 2 else ""})
    manifest_io.write(out / "manifest.tsv", rows)
    return out / "manifest.tsv"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", required=True)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--max-side", type=int, default=640)
    args = parser.parse_args(argv)
    print(generate(args.out, args.count, args.seed, max_side=args.max_side))


if __name__ == "__main__":
    main()
