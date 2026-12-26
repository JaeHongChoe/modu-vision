"""Write the score of every photo behind the prototype's tables, so that anyone can recount them.

The same fits, seeds and splits as prototype.py (whose functions are used), but nothing is counted here: recount.py does
that. One pair of files per piece:
  photos-<piece>.csv.gz  unit, seed, curve (labelled defects of a learning curve, else empty), part (fit, half1, half2,
                         a, b), sha, truth, resnet18 and dinov2_s (score for "good", four decimals)
  lines-<piece>.csv      unit, seed, curve, backbone, fitDefects, former (the pass line up to 2026-12-22), strict (above
                         every training defect); 1.01 means no line

  python scripts/research/recheck_burden/rescore.py --plans DIR --features DIR --out DIR --piece NAME
      [--units A,B | --but A,B] [--seeds 0,1] [--curves]
"""
import argparse
import csv
import gzip
import json
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

import prototype as study
import numpy as np

BACKBONES = ("resnet18", "dinov2_s")


def one(job):
    unit, seed, curves = job
    parts, shas = UNITS[unit]
    rng = np.random.default_rng([20261222, seed])       # the same draws, in the same order, as prototype.one
    good = {k: np.array(v["good"], bool) for k, v in parts.items()}
    fit_rows = study.half(good["pool"], rng, .70)
    rest = np.flatnonzero(~fit_rows)
    first = study.half(good["pool"][rest], rng, .5)
    if curves:
        every, bad = np.flatnonzero(good["pool"]), rng.permutation(np.flatnonzero(~good["pool"]))
        fits = [(n, np.sort(np.r_[every, bad[:n]])) for n in study.CURVE if n <= len(bad)]
        uses = [("b", "b", np.arange(len(good["b"])))]
    else:
        fits = [("", np.flatnonzero(fit_rows))]
        uses = [("pool", "fit", np.flatnonzero(fit_rows)), ("pool", "half1", rest[first]), ("pool", "half2", rest[~first]),
                *((k, k, np.arange(len(good[k]))) for k in ("a", "b") if len(good[k]))]
    photos, lines = [], []
    for curve, rows in fits:
        score = {}
        for key in BACKBONES:
            score[key], former, strict = study.product_fit(parts["pool"][key][rows], good["pool"][rows])
            lines.append((unit, seed, curve, key, int((~good["pool"][rows]).sum()), former, strict))
        for part, use, chosen in uses:
            values = [score[key](parts[part][key][chosen]) for key in BACKBONES] if len(chosen) else [[], []]
            photos += [(unit, seed, curve, use, shas[part][i], "good" if good[part][i] else "defect", f"{r:.4f}", f"{d:.4f}")
                       for i, r, d in zip(chosen, *values, strict=True)]
    return photos, lines


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("plans", "features", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--piece", required=True)
    parser.add_argument("--units", default="")
    parser.add_argument("--but", default="")
    parser.add_argument("--seeds", default="0,1,2,3,4")
    parser.add_argument("--curves", action="store_true")
    parser.add_argument("--lanes", type=int, default=4)
    args = parser.parse_args()
    chosen, left_out = (set(filter(None, x.split(","))) for x in (args.units, args.but))
    plans = {p.stem: p for p in sorted(args.plans.glob("*.json"))}
    if chosen | left_out > plans.keys():
        parser.error("unknown unit")
    units = [u for u in plans if (u in chosen if chosen else u not in left_out)
             and (not args.curves or u == "pcb-ind" or u.endswith("pooled") or u.startswith("visa-"))]
    UNITS = {}
    for unit, parts in study.load(args.plans, args.features, units):
        body = json.loads(plans[unit].read_text(encoding="utf-8"))["parts"]
        UNITS[unit] = parts, {name: [row[2] for row in rows] for name, rows in body.items()}
    jobs = [(u, int(s), args.curves) for s in args.seeds.split(",") for u in units]
    args.out.mkdir(parents=True, exist_ok=True)
    photo_file, line_file = args.out / f"photos-{args.piece}.csv.gz", args.out / f"lines-{args.piece}.csv"
    partial = photo_file.with_suffix(".partial")
    with gzip.open(partial, "wt", newline="", encoding="utf-8") as p, line_file.open("w", newline="", encoding="utf-8") as q:
        photos, lines = csv.writer(p), csv.writer(q)
        photos.writerow(("unit", "seed", "curve", "part", "sha", "truth", *BACKBONES))
        lines.writerow(("unit", "seed", "curve", "backbone", "fitDefects", "former", "strict"))
        with ProcessPoolExecutor(args.lanes, mp_context=get_context("fork")) as pool:
            for job, (rows, own) in zip(jobs, pool.map(one, jobs), strict=True):
                photos.writerows(rows)
                lines.writerows(own)
                print(*job, len(rows), flush=True)
    partial.rename(photo_file)      # the file appears only when it is complete
