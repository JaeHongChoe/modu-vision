"""Dense patch benchmark. The private manifest is a JSON object with recipe and evaluation rows."""

import argparse
from collections import Counter
import json
from pathlib import Path
import sys
import time
import numpy as np
from PIL import Image
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend/engine"))
from dense_patch import normalize, photo, scan


def truth_regions(target, classes):
    if not target:
        return []
    with Image.open(target) as im:
        a = np.asarray(im)
    out = []
    for i in np.unique(a):
        if i in (0, 255):
            continue
        ids, _ = ndimage.label(a == i, np.ones((3, 3)))
        for n, (ys, xs) in enumerate(ndimage.find_objects(ids), 1):
            y, x = np.nonzero(ids[ys, xs] == n)
            out.append((classes[i], y + ys.start, x + xs.start))
    return out


def localization(maps, threshold, cell, *, max_box_share=1.0):
    hits = Counter()
    totals = Counter()
    areas = []
    false = iou_hits = 0
    for scores, (h, w), regions in maps:
        ids, n = ndimage.label(scores >= threshold, np.ones((3, 3)))
        boxes = [
            (
                xs.start * cell,
                ys.start * cell,
                min(w, xs.stop * cell),
                min(h, ys.stop * cell),
            )
            for ys, xs in ndimage.find_objects(ids)
        ]
        areas.extend(
            (right - left) * (bottom - top) / (h * w)
            for left, top, right, bottom in boxes
        )
        found = set()
        pairs = []
        for j, (cls, y, x) in enumerate(regions):
            totals[cls] += 1
            covering = set()
            cx, cy = x.mean(), y.mean()
            xmin, xmax, ymin, ymax = x.min(), x.max(), y.min(), y.max()
            for k, (left, top, right, bottom) in enumerate(boxes):
                # Oversized suggestions remain in the workload as false candidates.
                if (right - left) * (bottom - top) > h * w * max_box_share:
                    continue
                if xmax < left or xmin >= right or ymax < top or ymin >= bottom:
                    continue
                overlap = int(
                    np.count_nonzero(
                        (x >= left) & (x < right) & (y >= top) & (y < bottom)
                    )
                )
                if left <= cx < right and top <= cy < bottom or 2 * overlap >= len(y):
                    covering.add(k)
                iou = overlap / (len(y) + (right - left) * (bottom - top) - overlap)
                if iou >= 0.1:
                    pairs.append((iou, j, k))
            if covering:
                hits[cls] += 1
            found.update(covering)
        matched = set()
        used = set()
        for _, j, k in sorted(pairs, reverse=True):
            if j not in matched and k not in used:
                iou_hits += 1
                matched.add(j)
                used.add(k)
        false += n - len(found)
    return dict(
        hits=hits,
        total=totals,
        falsePerPhoto=false / len(maps),
        medianArea=float(np.median(areas)) if areas else None,
        maxArea=max(areas, default=None),
        iouHits=iou_hits,
        threshold=float(threshold),
        candidates=len(areas),
    )


def evaluate(meta, forward, rows, *, scanner=scan):
    result = {}
    for cohort in sorted({r["cohort"] for r in rows}):
        counts = Counter()
        by_type = {}
        times = []
        maps = []
        for r in rows:
            if r["cohort"] != cohort:
                continue
            tic = time.perf_counter()
            rgb = photo(r["path"])
            s, _, peak = scanner(rgb, meta, forward)
            times.append(time.perf_counter() - tic)
            pred = "NG" if peak >= meta["threshold"] else "REVIEW"
            counts[("bad" if r["defect"] else "good") + pred] += 1
            regions = truth_regions(r.get("mask"), r.get("classes", []))
            photo_types = {g[0] for g in regions}
            if r.get("defectType"):
                photo_types.add(r["defectType"])
            for cls in photo_types:
                by_type.setdefault(cls, Counter())[pred] += 1
            if regions or not r["defect"]:
                maps.append((s, rgb.shape[:2], regions))
        metrics = dict(
            counts=counts,
            byType=by_type,
            seconds=float(np.mean(times)),
            medianSeconds=float(np.median(times)),
            photos=len(times),
        )
        if any(g for _, _, g in maps):
            # Empirical curve including both endpoints. Mid/low thresholds make
            # full-photo candidates visible; ties prefer more compact candidates.
            vals = np.concatenate([s.ravel() for s, _, _ in maps])
            thresholds = np.unique(
                [
                    0,
                    meta["threshold"],
                    1.000001,
                    *np.quantile(
                        vals,
                        np.r_[
                            np.linspace(0.05, 0.9, 18),
                            np.linspace(0.91, 0.99, 9),
                            0.995,
                            0.997,
                            0.999,
                            0.9995,
                            0.9999,
                            1,
                        ],
                    ),
                ]
            )
            curve = [localization(maps, t, meta["cellSize"]) for t in thresholds]

            def rank(row):
                return (
                    -sum(row["hits"].values()),
                    row["medianArea"] if row["medianArea"] is not None else 1,
                    row["falsePerPhoto"],
                )

            metrics["froc"] = {
                b: min((r for r in curve if r["falsePerPhoto"] <= b), key=rank)
                for b in (1, 3, 5)
            }
            compact = [
                localization(maps, t, meta["cellSize"], max_box_share=0.01)
                for t in thresholds
            ]
            metrics["compactFroc"] = {
                b: min((r for r in compact if r["falsePerPhoto"] <= b), key=rank)
                for b in (1, 3, 5)
            }
            metrics["atOperatingPoint"] = localization(
                maps, meta["threshold"], meta["cellSize"]
            )
        result[cohort] = metrics
    return result


def generated(root):
    rng = np.random.default_rng(811)
    rows = []
    evaluation = []
    root.mkdir(exist_ok=True, parents=True)
    for split, n in (("train", 40), ("val", 12), ("test", 24)):
        for i in range(n):
            rgb = rng.normal(105, 12, (400, 480, 3)).clip(0, 255).astype(np.uint8)
            mask = np.zeros(rgb.shape[:2], np.uint8)
            if i % 2:
                x, y = rng.integers(16, 340, size=2)
                mask[y : y + 22, x : x + 22] = 1
                rgb[mask == 1] = [205, 40, 55]
            path = root / f"{split}{i}.png"
            target = root / f"{split}{i}-mask.png"
            Image.fromarray(rgb).save(path)
            Image.fromarray(mask).save(target)
            rows.append([str(path), str(target), split])
            if split == "test":
                evaluation.append(
                    dict(
                        path=str(path),
                        mask=str(target),
                        defect=bool(i % 2),
                        cohort="generated",
                        classes=["background", "spot"],
                    )
                )
    return dict(
        recipe=dict(rows=rows, task="segmentation", classes=["background", "spot"]),
        evaluation=evaluation,
    )


def main():
    import onnxruntime as ort

    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--size", type=int, default=256)
    parser.add_argument("--stride", type=int, default=128)
    parser.add_argument("--epochs", type=int, default=36)
    parser.add_argument("--unfreeze", type=int, default=0)
    parser.add_argument("--cpu-timing", action="store_true")
    parser.add_argument("--evaluate-onnx", choices=["cpu", "cuda"])

    parser.add_argument("--synthesis", choices=["syntheticOnly", "mixed"])
    parser.add_argument("--synthetic-per-good", type=float, default=1)
    parser.add_argument("--good-fraction", type=float, default=1)
    args = parser.parse_args()
    root = args.output
    root.mkdir(parents=True, exist_ok=True)
    data = (
        json.loads(args.manifest.read_text(encoding="utf-8"))
        if args.manifest
        else generated(root / "generated")
    )
    if args.evaluate_onnx:
        options = ort.SessionOptions()
        options.intra_op_num_threads = 4
        provider = (
            "CUDAExecutionProvider"
            if args.evaluate_onnx == "cuda" else "CPUExecutionProvider"
        )
        session = ort.InferenceSession(
            str(root / "patch.onnx"), options, providers=[provider]
        )
        if session.get_providers()[0] != provider:
            raise RuntimeError(f"Requested provider unavailable: {provider}")
        meta = json.loads((root / "model_meta.json").read_text(encoding="utf-8"))
        forward = lambda batch: session.run(None, {"tiles": batch})[0]
        forward(normalize(np.zeros((16, meta["patchSize"], meta["patchSize"], 3), np.uint8)))
        result = evaluate(meta, forward, data["evaluation"])
        dest = root / f"onnx-{args.evaluate_onnx}.json"
        dest.write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(f"Wrote {dest.name}", flush=True)
        return

    from dense_patch_fit import fit
    import torch

    recipe = data["recipe"]
    recipe.update(
        device="cuda",
        advanced=dict(
            model=args.model,
            patchSize=args.size,
            stride=args.stride,
            epochs=args.epochs,
            unfreezeBlocks=args.unfreeze,
        ),
    )
    if args.synthesis:
        recipe["advanced"]["synthesis"] = dict(mode=args.synthesis, syntheticPerGood=args.synthetic_per_good)
        if args.good_fraction < 1:
            from dense_patch_fit import annotations
            rng = np.random.default_rng(713)
            keep = []
            for row in recipe["rows"]:
                if row[2] == "train":
                    with Image.open(row[0]) as im:
                        _, defect = annotations(recipe,row[1],(im.height,im.width))
                    if not defect and rng.random() >= args.good_fraction:
                        continue
                keep.append(row)
            recipe["rows"] = keep
    model, meta = fit(recipe, root)
    with torch.no_grad():
        result = evaluate(
            meta,
            lambda b: model(torch.from_numpy(b).cuda()).cpu().numpy(),
            data["evaluation"],
        )
    if args.cpu_timing:
        so = ort.SessionOptions()
        so.intra_op_num_threads = 4
        sess = ort.InferenceSession(
            str(root / "patch.onnx"), so, providers=["CPUExecutionProvider"]
        )
        times = []
        for r in data["evaluation"][:3]:
            start = time.monotonic()
            rgb = photo(r["path"])
            scan(rgb, meta, lambda b: sess.run(None, {"tiles": b})[0])
            times.append(time.monotonic() - start)
        result["cpuSeconds"] = times
    (root / "metrics.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print("RESULT", json.dumps(result), flush=True)
    if not args.manifest:
        gen = result["generated"]
        assert (
            gen["counts"].get("goodNG", 0) <= 1
            and gen["counts"].get("badREVIEW", 0) <= 1
            and gen["atOperatingPoint"]["hits"].get("spot", 0) >= 11
        ), gen


if __name__ == "__main__":
    main()
