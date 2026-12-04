"""Measure binary SegNeXt on the frozen real-photo manifests with native 256px tiles."""

import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image

from measure_dense_patch import evaluate, photo
from segmentation_geometry import windows


def scan_scores(rgb, meta, forward):
    h, w = rgb.shape[:2]
    grid = np.zeros(((h + 15) // 16, (w + 15) // 16), np.float32)
    for x, y, r, b in windows((w, h), 256):
        tile = (
            np.array(
                Image.fromarray(rgb[y:b, x:r]).resize(
                    (256, 256), Image.Resampling.BILINEAR
                ),
                dtype=np.float32,
            )
            / 255
        )
        scores = forward(
            ((tile - np.float32(meta["mean"])) / np.float32(meta["std"])).transpose(
                2, 0, 1
            )[None]
        )[0, 1]
        region = grid[y // 16 : (b + 15) // 16, x // 16 : (r + 15) // 16]
        # One maximum foreground probability per native 16px evaluation cell.
        native = np.asarray(
            Image.fromarray(scores).resize((r - x, b - y), Image.Resampling.NEAREST)
        )
        padded = np.pad(
            native,
            (
                (0, 16 * region.shape[0] - native.shape[0]),
                (0, 16 * region.shape[1] - native.shape[1]),
            ),
        )
        region[:] = padded.reshape(region.shape[0], 16, region.shape[1], 16).max(
            axis=(1, 3)
        )
    return grid, None, float(grid.max())


def main():
    from getitune_fit import fit
    import onnxruntime as ort

    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--good-manifest", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--mode", choices=("syntheticOnly", "mixed"), required=True)
    parser.add_argument("--epochs", type=int, default=2)
    args = parser.parse_args()
    root = args.output
    root.mkdir(parents=True, exist_ok=True)
    obj = json.loads(args.manifest.read_text(encoding="utf-8"))
    src = obj["recipe"]["rows"].copy()
    if args.good_manifest:
        folders = json.loads(args.good_manifest.read_text(encoding="utf-8"))["recipe"]
        src.extend(
            [p, None, s]
            for p, label, s, *_ in folders["rows"]
            if label in folders["normal_classes"]
        )
    held = {r["path"] for r in obj["evaluation"]}

    def digest(path):
        with open(path, "rb") as f:
            return hashlib.file_digest(f, "sha256").hexdigest()

    held_hashes = {digest(p) for p in held}
    subsets = defaultdict(set)
    for p, m, s, *_ in src:
        subsets[digest(p)].add(s)
    recipe = dict(
        task="segmentation",
        classes=["background", "defect"],
        input_size=256,
        tileSize=256,
        shortEdgeP10At256=None,
        shortEdgeP10At512=None,
        device="cuda",
        pretrained=False,
        preset="fast",
        epochs=args.epochs,
        batch=8,
        advanced=dict(
            model="segnext_t",
            seed=42,
            synthesis=dict(
                mode=args.mode,
                realFraction=1,
                syntheticPerGood=1,
                pasteFraction=0.5 if args.mode == "mixed" else 0,
                size=[8, 48],
                targetClass="defect",
            ),
        ),
        rows=[],
    )
    validation = []
    seen = set()
    with TemporaryDirectory(dir=root) as tmp:
        work = Path(tmp)
        for i, (p, m, s, *_) in enumerate(src):
            key = digest(p)
            if (
                s == "test"
                or key in held_hashes
                or len(subsets[key]) > 1
                or key in seen
            ):
                continue
            seen.add(key)
            if m:
                with Image.open(m) as im:
                    mask = im.point(lambda v: int(0 < v < 255))
            else:
                with Image.open(p) as im:
                    mask = Image.new("L", im.size)
            dest = work / f"truth-{i}.png"
            mask.save(dest)
            if s == "val":
                validation.append((p, mask.getbbox() is not None))
            recipe["rows"].append([p, str(dest), s, str(i), str(i)])
        path = root / "recipe.json"
        path.write_text(json.dumps(recipe), encoding="utf-8")
        if not (root / "segmenter.onnx").is_file():
            fit(path, work)
    ort.preload_dlls()
    sess = ort.InferenceSession(
        str(root / "segmenter.onnx"), providers=["CUDAExecutionProvider"]
    )
    if sess.get_providers()[0] != "CUDAExecutionProvider":
        raise RuntimeError("GPU ONNX Runtime required")
    meta = json.loads((root / "model_meta.json").read_text(encoding="utf-8"))
    meta["cellSize"] = 16
    forward = lambda a: sess.run(None, {sess.get_inputs()[0].name: a})[0]
    val = [(d, scan_scores(photo(p), meta, forward)[2]) for p, d in validation]
    pos = [s for d, s in val if d]
    neg = [s for d, s in val if not d]
    cutoff = min(pos) if neg and pos else min([0.5, *pos])
    if pos and neg and max(neg) < min(pos):
        cutoff = (max(neg) + min(pos)) / 2
    meta["threshold"] = max(1e-7, cutoff - 1e-6)
    result = evaluate(meta, forward, obj["evaluation"], scanner=scan_scores)
    (root / "metrics.json").write_text(json.dumps(result, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
