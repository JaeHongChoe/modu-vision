"""Cache the product's own frozen features for every photo of the fixed plans, in independent shards.

Each photo is decoded once for both networks. Preprocessing is the product's (frozen_features.extract); --check compares
a few photos with that function.

  python scripts/research/recheck_burden/features.py --plans DIR --out DIR --shard 0/8 [--check]
  ... --first UNIT,UNIT --shard 0/13   the photos of these units fill the first shards
"""
import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "backend/engine"))
import torch  # noqa: E402
from PIL import Image  # noqa: E402
from frozen_features import MEAN, STD, Features, extract  # noqa: E402

BACKBONES = ("resnet18", "dinov2_s")


def pixels(path):
    with Image.open(path) as image:
        resized = image.convert("RGB").resize((256, 256), Image.Resampling.BILINEAR)
        values = np.asarray(resized, dtype=np.float32) / 255
    return ((values - np.float32(MEAN)) / np.float32(STD)).transpose(2, 0, 1)


@torch.inference_mode()
def both(models, paths):
    out = {key: [] for key in models}
    with ThreadPoolExecutor(4) as pool:
        for start in range(0, len(paths), 32):
            batch = torch.from_numpy(np.stack(list(pool.map(pixels, paths[start:start + 32]))))
            for key, model in models.items():
                out[key].append(model(batch).numpy())
    return {key: np.concatenate(rows).astype(np.float32) for key, rows in out.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--plans", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--shard", default="0/1")
    parser.add_argument("--first", default="")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    k, n = map(int, args.shard.split("/"))
    args.out.mkdir(parents=True, exist_ok=True)
    paths, leading, first = {}, set(), args.first.split(",")
    for plan in sorted(args.plans.glob("*.json")):
        for rows in json.loads(plan.read_text(encoding="utf-8"))["parts"].values():
            paths.update({sha: path for path, _, sha in rows})
            if plan.stem in first:
                leading.update(row[2] for row in rows)
    mine = sorted(paths)[k::n]
    if args.first:
        order = sorted(paths, key=lambda sha: (sha not in leading, sha))
        mine = order[k * len(order) // n:(k + 1) * len(order) // n]
    torch.set_num_threads(4)
    models = {key: Features(key).eval() for key in BACKBONES}
    if args.check:
        sample = [paths[s] for s in mine[:40]]
        for key, x in both(models, sample).items():
            print(key, "largest difference from the product's extract", float(np.abs(x - extract(models[key], sample, "cpu")).max()))
        raise SystemExit
    target = args.out / f"features-{k}of{n}.npz"
    np.savez(target, sha=np.array(mine), **both(models, [paths[s] for s in mine]))
    print(target.name, len(mine))
