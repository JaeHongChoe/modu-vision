"""Replay the archived combined-view recipe and keep all individual measurements on server."""

import itertools
import json
import os
from pathlib import Path
import time

import numpy as np
import onnx
from onnx import numpy_helper
from PIL import Image
import torch

from backend.engine.patchcore_fit import fit
from backend.engine.patchcore_tiles import tiles


@torch.inference_mode()
def run():
    data = Path(os.environ["MV_DATA"])
    recipe_dir = Path(os.environ["TMPDIR"]) / "diagnostic"
    cfg = json.loads((recipe_dir / "patchcore-input.json").read_text(encoding="utf-8"))
    bank_shape = (cfg["bankLimit"], 1536)
    # Read the original memory_bank; the graph also has a transposed MatMul initializer.
    arrays = [
        numpy_helper.to_array(w)
        for w in onnx.load(recipe_dir / "patchcore.onnx").graph.initializer
        if w.name == "model.memory_bank" and tuple(w.dims) == bank_shape
    ]
    if not arrays:
        raise RuntimeError("Missing memory bank in exported graph")
    bank = arrays[0]
    model = fit(cfg["paths"][:1], "cuda", 256, 32, backbone="wide_resnet50_2", mode="whole")
    model.model.memory_bank = torch.tensor(bank.copy(), device="cuda")
    source = data / "quality-runs/quality-defaults-20261203/final-private/private-c/patchcore_auto/42"
    rows = json.loads((source / "score-rows.json").read_text(encoding="utf-8"))
    masks = json.loads(
        (data / "quality-runs/dense-patch-20261201/private-c-eval.json").read_text(encoding="utf-8")
    )
    paths = {p: m for p, m, s in masks["recipe"]["rows"] if s == "test"}
    out = data / "quality-runs/quality-followup-20261203/maps.jsonl"
    out.touch(exist_ok=False)
    for row in rows:
        while os.getloadavg()[0] > 40:
            time.sleep(30)
        p = row["photoId"]
        result = None
        for batch in itertools.batched(tiles(p, 256, 32, mode="combined"), 12):
            coords, patches = zip(*batch)
            maps = model(torch.from_numpy(np.stack(patches)).cuda())[:, 0].cpu().numpy()
            for (x, y, w, h, width, height), grid in zip(coords, maps, strict=True):
                if result is None:
                    result = np.array(
                        Image.fromarray(grid).resize((width, height), Image.Resampling.BILINEAR)
                    )
                else:
                    area = result[y : y + h, x : x + w]
                    np.maximum(area, grid[:h, :w], out=area)
        h, w = result.shape
        grid = result[::8, ::8]
        py, px = np.unravel_index(np.argmax(result), result.shape)
        rect = result[h // 10 : -h // 10, w // 10 : -w // 10]
        med, q99, q999 = np.quantile(grid, [0.5, 0.99, 0.999])
        mad = np.median(np.abs(grid - med))
        mx = float(result.max())
        stats = dict(
            peak=mx / (1 + mx),
            central=float(rect.max()),
            robust=float(q999),
            standard=(mx - med) / max(mad, 1e-9),
            outside=bool(py < h // 10 or py >= h - h // 10 or px < w // 10 or px >= w - w // 10),
        )
        with Image.open(p) as opened:
            opened.draft("L", (1024, 683))
            image = np.asarray(opened.convert("L").resize((grid.shape[1], grid.shape[0])))
        # Binary silhouettes are unavailable. Report photometric and edge proxies separately.
        gy, gx = np.gradient(image.astype(np.float32))
        magnitude = np.hypot(gy, gx)
        iy, ix = min(py // 8, image.shape[0] - 1), min(px // 8, image.shape[1] - 1)
        stats["peakEdgePercentile"] = float(np.mean(magnitude <= magnitude[iy, ix]))
        stats["peakInBrightFlatArea"] = bool(image[iy, ix] >= 245 and magnitude[iy, ix] < 2)
        if paths.get(p) and row["label"] == "defect":
            with Image.open(paths[p]) as im:
                mask = np.asarray(im) > 0
            stats["peakOnDefect"] = bool(mask[py, px])
            lesion = result[mask]
            stats["lesionMax"] = float(lesion.max())
            stats["lesionMedianRank"] = float(np.mean(grid <= np.median(lesion)))
        with out.open("a", encoding="utf-8") as f:
            f.write(json.dumps(dict(row, **stats)) + "\n")


if __name__ == "__main__":
    run()
