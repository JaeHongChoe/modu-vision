"""Fix every split of the re-check burden study before any score exists.

Each unit (one project of a customer) is a list of distinct photos with a truth, divided once, by a seed, into
  pool   imported with its label; the product trains on it and makes its own train / validation / test split
  a      the first production batch: inspected, then every photo confirmed by its truth
  b      the held-out batch: inspected last, never imported, never used to choose anything
Identical bytes are kept once (a photo under both truths is dropped). Private units are written only under --out on the
server; the repository gets counts.

  python scripts/research/recheck_burden/plan.py --data DIR --out DIR
"""
import argparse
import csv
import hashlib
import json
import random
import sys
from collections import Counter
from pathlib import Path

SEED = 20261222
SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp"}
# unit kind -> (pool, a, b) as (good, defect); None takes what is left
SIZES = {
    "visa": ((300, 45), (100, 25), (100, 30)),
    "dagm": ((300, 45), (100, 45), (200, 60)),
    "dagm-large": ((600, 210), (100, 40), (300, 50)),
    # Few training defects, so that one part keeps enough separate defects for the field condition and a held-out set.
    "dagm-evidence": ((400, 60), (200, 130), (1000, 110)),
    "visa-pooled": ((1800, 600), (300, 250), (1500, 350)),
    "dagm-pooled": ((1800, 600), (300, 250), (1500, 350)),
    "pcb-ind": ((64, 600), (20, 200), (None, 400)),
}


def digest(path):
    with open(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def distinct(goods, defects):
    good = {digest(p): str(p) for p in sorted(map(str, goods))}
    bad = {digest(p): str(p) for p in sorted(map(str, defects))}
    both = good.keys() & bad.keys()
    return (sorted((h, p) for h, p in good.items() if h not in both),
            sorted((h, p) for h, p in bad.items() if h not in both), len(both))


def divide(unit, goods, defects, sizes):
    goods, defects, both = distinct(goods, defects)
    random.Random(f"{SEED}:{unit}:good").shuffle(goods)
    random.Random(f"{SEED}:{unit}:defect").shuffle(defects)
    parts, gi, di = {}, 0, 0
    for name, (g, d) in zip(("pool", "a", "b"), sizes, strict=True):
        g = len(goods) - gi if g is None else g
        d = len(defects) - di if d is None else d
        parts[name] = [[p, "good", h] for h, p in goods[gi:gi + g]] + [[p, "defect", h] for h, p in defects[di:di + d]]
        gi, di = gi + g, di + d
    return dict(unit=unit, droppedBothTruths=both, parts=parts)


def visa(root, name):
    goods, defects = [], []
    with (root / name / "image_anno.csv").open(encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            (goods if row["label"] == "normal" else defects).append(root / row["image"])
    return goods, defects


def dagm(root, name):
    goods, defects = [], []
    for part in ("Train", "Test"):
        folder = root / name / part
        lines = (folder / "Label" / "Labels.txt").read_text(encoding="utf-8").splitlines()[1:]
        bad = {line.split()[2] for line in lines if len(line.split()) >= 3 and line.split()[1] == "1"}
        for path in (p for p in folder.iterdir() if p.suffix.lower() == ".png"):
            (defects if path.name in bad else goods).append(path)
    return goods, defects


def pcb_ind(root):
    goods, defects = [], []
    for split in ("train", "val", "test"):
        for path in (root / "YOLO/images" / split).iterdir():
            label = root / "YOLO/labels" / split / (path.stem + ".txt")
            (defects if label.is_file() and label.read_text(encoding="utf-8").strip() else goods).append(path)
    return goods, defects


def photos(folder):
    return sorted(p for p in folder.rglob("*") if p.suffix.lower() in SUFFIXES)


def private_a(root):
    return photos(root / "classification/ok"), photos(root / "classification/ng")


def private_c(root):
    """Whole production lots go to one side. No lot holds both truths, so lot and truth are confounded in this set."""
    sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "rebuild"), str(Path(__file__).resolve().parents[3])]
    from private_anomaly import private_c_groups
    lots = private_c_groups(root)
    sides = {"good": {}, "defect": {}}
    for source, good in [(root / "additional.jsonl", "extra_good")] + [(p, "ok") for p in root.glob("**/inputs/*.jsonl")]:
        for line in source.read_text(encoding="utf-8").splitlines():
            record = json.loads(line)
            path = str(root / record["image_path"].lstrip("/"))
            sides["good" if record["cohort"] == good else "defect"].setdefault(lots[path], {})[digest(path)] = path
    parts = dict(pool=[], a=[], b=[])
    for truth, hold in (("good", 50), ("defect", 30)):
        names = sorted(sides[truth])
        random.Random(f"{SEED}:private-c:{truth}").shuffle(names)
        held = 0
        for name in names:
            rows = [[p, truth, h] for h, p in sorted(sides[truth][name].items())]
            parts["b" if held < hold else "pool"] += rows
            held += len(rows) if held < hold else 0
    return dict(unit="private-c", droppedBothTruths=0, parts=parts)


def folds(unit, goods, defects, count, hold):
    """Disjoint held-out slices; everything else is the pool (small private sets have no photos to spare for ``a``)."""
    goods, defects, both = distinct(goods, defects)
    random.Random(f"{SEED}:{unit}:good").shuffle(goods)
    random.Random(f"{SEED}:{unit}:defect").shuffle(defects)
    for k in range(count):
        b = [[p, "good", h] for h, p in goods[k * hold[0]:(k + 1) * hold[0]]]
        b += [[p, "defect", h] for h, p in defects[k * hold[1]:(k + 1) * hold[1]]]
        held = {row[2] for row in b}
        pool = [[p, "good", h] for h, p in goods if h not in held] + [[p, "defect", h] for h, p in defects if h not in held]
        yield dict(unit=f"{unit}-{k}", droppedBothTruths=both, parts=dict(pool=pool, a=[], b=b))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    public = args.data / "public"
    units = []
    names = sorted(p.parent.name for p in (public / "visa").glob("*/image_anno.csv"))
    pooled = [[], []]
    for name in names:
        g, d = visa(public / "visa", name)
        pooled[0] += g
        pooled[1] += d
        units.append(divide(f"visa-{name}", g, d, SIZES["visa"]))
    units.append(divide("visa-pooled", *pooled, SIZES["visa-pooled"]))
    pooled = [[], []]
    for k in range(1, 11):
        g, d = dagm(public / "dagm", f"Class{k}")
        pooled[0] += g
        pooled[1] += d
        units.append(divide(f"dagm-class{k}", g, d, SIZES["dagm-large" if k >= 7 else "dagm"]))
        if k >= 7:
            units.append(divide(f"dagm-class{k}-ev", g, d, SIZES["dagm-evidence"]))
    units.append(divide("dagm-pooled", *pooled, SIZES["dagm-pooled"]))
    units.append(divide("pcb-ind", *pcb_ind(public / "pcb-ind"), SIZES["pcb-ind"]))
    for root in sorted(p for p in args.data.iterdir() if (p / "additional.jsonl").is_file()):
        units.append(private_c(root))
    for root in args.data.iterdir():   # the private set with classification/ok and ng folders; its name stays here
        if (root / "classification/ok").is_dir():
            units += folds("private-a", *private_a(root), 4, (60, 8))
    for unit in units:
        path = args.out / f"{unit['unit']}.json"
        text = json.dumps(unit)
        if path.is_file() and path.read_text(encoding="utf-8") != text:
            raise SystemExit(f"{unit['unit']} already has a different plan; the splits are fixed once")
        path.write_text(text, encoding="utf-8")
        table = {k: dict(Counter(row[1] for row in rows)) for k, rows in unit["parts"].items()}
        fixed = hashlib.sha256(text.replace(str(args.data.resolve()), "").replace(str(args.data), "").encode()).hexdigest()
        print(unit["unit"], json.dumps(table), "dropped", unit["droppedBothTruths"], fixed[:16])


if __name__ == "__main__":
    main()
