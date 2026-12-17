"""Throughput benchmark of the input pipeline, and the sizing arithmetic used in the design document.

    python -m pretrain.bench loader --manifest M --root DIR [--shard-index I] --workers 0,4,8 --seconds 30
    python -m pretrain.bench sizing --gpu-rate 250 --bytes-per-image none=440000,1024=180000

``loader`` measures images per second of the full multi-crop pipeline (read, decode, crop, augment,
collate) per configuration, and per worker. Reading loose files and reading shards use the same
rows, crops and seed, so the difference is the storage layout.
"""
from __future__ import annotations

import argparse
import json
import time

from . import config as config_io
from . import data as data_io
from . import manifest as manifest_io


def loader_rate(manifest, data_cfg, crops, objective, seed, workers, seconds, batch, roots=None) -> dict:
    reader = data_io.build_reader(manifest, data_cfg, roots)
    sampler = data_io.build_sampler(manifest, data_cfg, seed, reader)
    dataset = data_io.MultiCropDataset(manifest, reader, crops, objective, 14, seed, use_masks=True)
    batches = data_io.RankBatches(sampler, 0, batch, 0, 1)
    images, started, first = 0, time.monotonic(), None
    for item in data_io.loader(dataset, batches, workers, 2):
        if first is None:
            first = time.monotonic()  # exclude worker start-up
            continue
        images += item["global"].shape[0]
        if time.monotonic() - first >= seconds:
            break
    elapsed = max(time.monotonic() - (first or started), 1e-9)
    rate = images / elapsed
    return {"workers": workers, "images": images, "seconds": round(elapsed, 2), "images_per_second": round(rate, 1),
            "images_per_second_per_worker": round(rate / max(workers, 1), 1),
            "startup_seconds": round((first or started) - started, 2)}


def sizing(gpu_rates: dict[str, float], bytes_per_image: dict[str, float], datasets=(250_000, 9_600_000),
           gpus=(2, 4, 8), scaling_efficiency: float = 0.9) -> dict:
    """Epoch hours = images / (rate per GPU x GPUs x efficiency); storage = images x bytes per image."""
    out = {"epoch_hours": {}, "storage_gb": {}, "assumptions": {"scaling_efficiency": scaling_efficiency}}
    for label, rate in gpu_rates.items():
        for n in datasets:
            for g in gpus:
                out["epoch_hours"][f"{label}|{n}|{g}"] = round(n / (rate * g * (scaling_efficiency if g > 1 else 1)) / 3600, 2)
    for setting, size in bytes_per_image.items():
        for n in datasets:
            out["storage_gb"][f"{setting}|{n}"] = round(n * size / 1e9, 1)
    return out


def stored_bytes(paths: list, short_sides=(0, 1024, 768, 512), quality: int = 90) -> dict:
    """Mean stored bytes per image at each shorter-side cap, encoding in memory (nothing is written)."""
    import numpy as np
    from .shards import encode
    out = {}
    sizes = {s: [] for s in short_sides}
    seconds = {s: 0.0 for s in short_sides}
    failures = 0
    for path in paths:
        try:
            data = open(path, "rb").read()
        except OSError:
            failures += 1
            continue
        for side in short_sides:
            started = time.monotonic()
            try:
                stored, *_ = encode(data, side, quality)
            except Exception:  # noqa: BLE001 - counted, not fatal
                failures += 1
                break
            seconds[side] += time.monotonic() - started
            sizes[side].append(len(stored))
    for side in short_sides:
        values = np.array(sizes[side], dtype=np.float64)
        out[str(side or "original")] = {"images": int(len(values)), "mean_bytes": float(values.mean()) if len(values) else None,
                                        "p90_bytes": float(np.percentile(values, 90)) if len(values) else None,
                                        "encode_ms_per_image": 1000 * seconds[side] / max(len(values), 1)}
    out["failures"] = failures
    return out


def compute_rate(cfg: dict, steps: int = 30, warmup: int = 5) -> dict:
    """GPU-only training speed: random crops through the configured student/teacher step (no data loading)."""
    import copy
    import torch
    from . import models, objectives, optim
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    o, c, t = cfg["objective"], cfg["crops"], cfg["train"]
    backbone = models.build_backbone({**cfg["model"], "init_weights": None})
    student = models.Network(backbone, o, {}).to(device)
    teacher = copy.deepcopy(student).eval().requires_grad_(False)
    opt = optim.build_optimizer(student, cfg["optim"])
    dino = objectives.DistillationLoss(o["head_dim"], o["student_temp"], o["center_momentum"]).to(device)
    b, g, l = t["batch_per_device"], c["global_count"], c["local_count"]
    grid = c["global_size"] // models.patch_size(backbone)
    dtype = torch.bfloat16 if device.type == "cuda" else torch.float32
    gx = torch.randn(g * b, 3, c["global_size"], c["global_size"], device=device)
    lx = torch.randn(l * b, 3, c["local_size"], c["local_size"], device=device) if l else None
    mask = torch.rand(g * b, grid * grid, device=device) < 0.3 if o["ibot_weight"] > 0 else None
    if device.type == "cuda":
        torch.cuda.reset_peak_memory_stats(device)
    started = None
    for step in range(warmup + steps):
        if step == warmup:
            if device.type == "cuda":
                torch.cuda.synchronize()
            started = time.monotonic()
        with torch.autocast(device.type, dtype=dtype, enabled=device.type == "cuda"):
            with torch.no_grad():
                t_out = teacher(gx, None, None, mask)
            s_out = student(gx, lx, mask)
            loss = objectives.dino_loss(dino, s_out["dino_global"], s_out.get("dino_local"), t_out["dino_global"], 0.07, g)
            if mask is not None:
                loss = loss + objectives.ibot_loss(dino, s_out["ibot"], t_out["ibot"], mask, 0.07)
        loss.backward()
        opt.step()
        opt.zero_grad(set_to_none=True)
    if device.type == "cuda":
        torch.cuda.synchronize()
    elapsed = time.monotonic() - started
    return {"arch": cfg["model"]["arch"], "batch": b, "global": f"{g}x{c['global_size']}", "local": f"{l}x{c['local_size']}",
            "images_per_second": round(steps * b / elapsed, 1),
            "max_memory_gib": round(torch.cuda.max_memory_allocated(device) / 2**30, 2) if device.type == "cuda" else None,
            "device": torch.cuda.get_device_name(device) if device.type == "cuda" else "cpu"}


def _pairs(text: str) -> dict:
    out = {}
    for item in text.split(","):
        key, _, value = item.partition("=")
        out[key] = float(value)
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("loader")
    p.add_argument("--config", default=None)
    p.add_argument("--set", action="append", default=[])
    p.add_argument("--manifest", required=True)
    p.add_argument("--root", action="append", default=[])
    p.add_argument("--shard-index", default=None)
    p.add_argument("--workers", default="0,2,4")
    p.add_argument("--seconds", type=float, default=20)
    p.add_argument("--batch", type=int, default=16)
    s = sub.add_parser("sizing")
    s.add_argument("--gpu-rate", required=True, help="label=images/s per GPU, comma-separated")
    s.add_argument("--bytes-per-image", required=True, help="setting=bytes, comma-separated")
    c = sub.add_parser("compute", help="GPU-only step speed and memory with random inputs")
    c.add_argument("--config", required=True)
    c.add_argument("--set", action="append", default=[])
    c.add_argument("--steps", type=int, default=30)
    b = sub.add_parser("bytes", help="stored bytes per image at several shorter-side caps (a random sample)")
    b.add_argument("--manifest", required=True)
    b.add_argument("--root", required=True)
    b.add_argument("--split", default=None)
    b.add_argument("--sample", type=int, default=400)
    b.add_argument("--short-sides", default="0,1024,768,512")
    b.add_argument("--quality", type=int, default=90)
    b.add_argument("--seed", type=int, default=0)
    args = parser.parse_args(argv)
    if args.command == "compute":
        print(json.dumps(compute_rate(config_io.load(args.config, args.set), args.steps)), flush=True)
        return
    if args.command == "bytes":
        import numpy as np
        from pathlib import Path
        rows = [r for r in manifest_io.read_rows(args.manifest) if args.split is None or r["split"] == args.split]
        chosen = np.random.default_rng(args.seed).choice(len(rows), min(args.sample, len(rows)), replace=False)
        paths = [Path(args.root) / rows[i]["path"] for i in sorted(chosen)]
        print(json.dumps(stored_bytes(paths, tuple(int(s) for s in args.short_sides.split(",")), args.quality), indent=1))
        return
    if args.command == "sizing":
        print(json.dumps(sizing(_pairs(args.gpu_rate), _pairs(args.bytes_per_image)), indent=1))
        return
    cfg = config_io.load(args.config, args.set)
    roots = {}
    for value in args.root:
        key, sep, path = value.partition("=")
        roots[key if sep else "*"] = path if sep else value
    manifest = manifest_io.load(args.manifest, splits=("train",), forbidden_sources=())
    results = []
    layouts = [("files", None)] + ([("shards", args.shard_index)] if args.shard_index else [])
    for layout, index in layouts:
        for workers in (int(w) for w in args.workers.split(",")):
            data_cfg = {**cfg["data"], "shard_index": index, "image_root": roots.get("*")}
            result = loader_rate(manifest, data_cfg, cfg["crops"], cfg["objective"], cfg["seed"], workers,
                                 args.seconds, args.batch, roots or None)
            result["layout"] = layout
            results.append(result)
            print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
