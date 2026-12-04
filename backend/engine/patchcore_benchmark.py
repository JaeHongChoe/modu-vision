"""Server-only benchmark. Emit aggregate counts and timings only."""

import argparse
import hashlib
import json
from pathlib import Path
import random
import tempfile
import time
import numpy as np
from PIL import Image, ImageDraw
import torch
from patchcore_fit import fit
from patchcore_tiles import score_map


def images(folder):
    return sorted(
        p
        for p in folder.rglob("*")
        if p.suffix.lower() in (".jpg", ".jpeg", ".bmp", ".png")
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("data", type=Path)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--size", type=int, default=256)
    ap.add_argument("--overlap", type=int, default=32)
    ap.add_argument("--shallow", action="store_true")
    ap.add_argument("--backbone", choices=["resnet18", "resnet34"], default="resnet18")
    ap.add_argument("--grayscale", action="store_true")
    ap.add_argument("--cpu", action="store_true")
    args = ap.parse_args()
    rng = random.Random(args.seed)
    digest = lambda p: hashlib.sha256(p.read_bytes()).digest()
    good, bad = [
        list({digest(p): p for p in images(args.data / "classification" / k)}.values())
        for k in ("ok", "ng")
    ]
    invalid = {digest(p) for p in bad}
    good = [p for p in good if digest(p) not in invalid]
    rng.shuffle(good)
    rng.shuffle(bad)
    cfg = {
        "tileSize": args.size,
        "overlap": args.overlap,
        "grayscale": args.grayscale,
        "backbone": args.backbone,
    }
    np.random.seed(42)
    torch.manual_seed(42)
    train_count = int(0.7 * len(good))
    val_end = train_count + (len(good) - train_count) // 2
    good_train, good_val, good_test = (
        good[:train_count],
        good[train_count:val_end],
        good[val_end:],
    )
    t = time.perf_counter()
    with torch.inference_mode():
        layers = ("layer1", "layer2") if args.shallow else ("layer2", "layer3")
        model = fit(
            good_train,
            "cuda",
            args.size,
            args.overlap,
            layers,
            args.backbone,
            args.grayscale,
        )
        fit_seconds = time.perf_counter() - t

        def score(p):
            return score_map(
                p, cfg, lambda b: model(torch.from_numpy(b).cuda()).cpu().numpy()
            )

        val = [float(score(p).max()) for p in bad[: len(bad) // 2]]
        threshold = min(val)
        val_good = [float(score(p).max()) for p in good_val]
        t = time.perf_counter()
        tests = [float(score(p).max()) for p in bad[len(val) :]]
        goods = [float(score(p).max()) for p in good_test]
        seconds = (time.perf_counter() - t) / (len(tests) + len(goods))
        report = dict(
            seed=args.seed,
            config=cfg,
            layers=layers,
            train=train_count,
            calibrationGood=len(val_good),
            calibrationFlagged=sum(s >= threshold for s in val_good),
            calibrationDefects=len(val),
            threshold=threshold,
            testDefects=len(tests),
            missed=sum(s < threshold for s in tests),
            testGood=len(goods),
            flagged=sum(s >= threshold for s in goods),
            secondsPerPhoto=seconds,
            fitSeconds=fit_seconds,
            peakMiB=torch.cuda.max_memory_allocated() / 2**20,
        )
        if args.cpu:
            import onnxruntime as ort

            with tempfile.TemporaryDirectory() as temp:
                dest = str(Path(temp) / "model.onnx")
                torch.onnx.export(
                    model,
                    torch.zeros(1, 3, args.size, args.size, device="cuda"),
                    dest,
                    opset_version=17,
                    dynamo=False,
                )
                options = ort.SessionOptions()
                options.intra_op_num_threads = 4
                sess = ort.InferenceSession(
                    dest, options, providers=["CPUExecutionProvider"]
                )
                t = time.perf_counter()
                cpu = [
                    float(
                        score_map(
                            p,
                            cfg,
                            lambda b: sess.run(None, {sess.get_inputs()[0].name: b})[0],
                        ).max()
                    )
                    for p in good_test[:10]
                ]
                report.update(
                    cpuSeconds=(time.perf_counter() - t) / len(cpu),
                    cpuMaxScoreDelta=max(abs(a - b) for a, b in zip(cpu, goods)),
                )
        annotations = {}
        for folder in ("labelme", "issue-cases"):
            totals = dict(photos=0, missed=0, polygons=0, overlaps=0, excluded=0)
            used = {digest(p) for p in good_train + good_val + bad[: len(val)]}
            for p in images(args.data / folder):
                if not p.with_suffix(".json").exists() or digest(p) in used:
                    totals["excluded"] += 1
                    continue
                annotation = json.loads(p.with_suffix(".json").read_text(encoding="utf-8"))
                if folder == "labelme":
                    annotations[digest(p)] = annotation
                else:
                    annotation = annotations.get(digest(p), annotation)
                a = score(p)
                if folder == "issue-cases":
                    totals.setdefault("caseScores", []).append([p.stem, float(a.max())])
                totals["photos"] += 1
                totals["missed"] += int(a.max() < threshold)
                for shape in annotation.get("shapes", []):
                    pts = [tuple(pt) for pt in shape["points"]]
                    mask = Image.new("1", (a.shape[1], a.shape[0]))
                    if len(pts) >= 3:
                        ImageDraw.Draw(mask).polygon(pts, fill=1)
                    elif len(pts) == 2:
                        ImageDraw.Draw(mask).rectangle(pts, fill=1)
                    else:
                        continue
                    totals["polygons"] += 1
                    totals["overlaps"] += int(
                        np.any((a >= threshold) & np.asarray(mask))
                    )
            report[folder] = totals
        print("RESULT", json.dumps(report), flush=True)


if __name__ == "__main__":
    main()
