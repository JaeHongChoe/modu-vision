"""Fix which photos the gate-opening demonstration trains on, streams in the field, and keeps unseen. Reads no score.

The rule for choosing the items is written in docs/research/gate-open-demo-2026-12-22.md, section 1.

  python scripts/research/gate_open/plan.py --concrete DIR --pcb DIR --out DIR

Each plan holds [path, truth, SHA-256, real part or ""] rows in arrival order. An existing plan is never changed.
"""
import argparse
import hashlib
import json
import random
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SEED, REPEATS = 20261223, 3
# (good, defect) per run; the field stream and the unseen remainder hold 5% defects. Runs 0 and 1 are random draws that
# share no photo. Run 2 ("lots") takes the parts from successive ranges of the file number instead, because patches cut
# from one wall photo may carry neighbouring numbers; it reuses photos of runs 0 and 1.
CONCRETE = dict(pool=(600, 240), field=(3040, 160), unseen=(5700, 300))
RANGES = dict(pool=(0, .30), field=(.30, .65), unseen=(.65, 1))
# PCB-IND has 127 good photos in all, so its streams are mostly defects. Whole board numbers go to one side, and
# the field and the remainder take one defect photo per board number.
PCB = dict(pool=(64, 240), field=(20, 160), unseen=(None, None))


def digest(path):
    with open(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def digests(paths):
    with ThreadPoolExecutor(4) as pool:
        return list(zip(pool.map(digest, paths), paths))


def distinct(paths):
    return dict(digests(sorted(map(str, paths))))


def arrival(rows, tag):
    rows = sorted(rows, key=lambda r: r[2])
    random.Random(f"{SEED}:{tag}:arrival").shuffle(rows)
    return rows


def concrete(root):
    good, bad = distinct(root.glob("*/Negative/*.jpg")), distinct(root.glob("*/Positive/*.jpg"))
    both = good.keys() & bad.keys()
    sides = {}
    for truth, found in (("good", good), ("defect", bad)):
        sides[truth] = [[p, truth, h, ""] for h, p in sorted(found.items(), key=lambda x: Path(x[1]).name) if h not in both]
    mixed = {truth: random.Random(f"{SEED}:concrete:{truth}").sample(rows, len(rows)) for truth, rows in sides.items()}
    taken = {truth: iter(rows) for truth, rows in mixed.items()}
    for unit in ("concrete-0", "concrete-1", "concrete-lots"):
        parts = {}
        for name, sizes in CONCRETE.items():
            rows = []
            for truth, n in zip(("good", "defect"), sizes):
                if unit == "concrete-lots":
                    low, high = (int(edge * len(sides[truth])) for edge in RANGES[name])
                    rows += random.Random(f"{SEED}:{unit}:{name}:{truth}").sample(sides[truth][low:high], n)
                else:
                    rows += [next(taken[truth]) for _ in range(n)]
            parts[name] = arrival(rows, f"{unit}:{name}")
        yield dict(unit=unit, droppedBothTruths=len(both), parts=parts)


def pcb(root):
    boards = defaultdict(lambda: dict(good=[], defect=[]))
    seen = set()
    for split in ("train", "val", "test"):
        for sha, path in digests(sorted((root / "YOLO/images" / split).iterdir())):
            label = root / "YOLO/labels" / split / (path.stem + ".txt")
            if sha in seen:
                continue
            seen.add(sha)
            truth = "defect" if label.is_file() and label.read_text(encoding="utf-8").strip() else "good"
            number = path.name.split("_")[0]
            boards[number][truth].append([str(path), truth, sha, number])
    for k in range(REPEATS):
        rng = random.Random(f"{SEED}:pcb:{k}")
        with_good = sorted(n for n, b in boards.items() if b["good"])
        only_bad = sorted(n for n, b in boards.items() if not b["good"])
        rng.shuffle(with_good)
        rng.shuffle(only_bad)
        parts = dict(pool=[], field=[], unseen=[])
        for number in with_good:                       # the few good photos decide where these boards go
            have = {p: sum(r[1] == "good" for r in rows) for p, rows in parts.items()}
            side = next((p for p in ("pool", "field") if have[p] < PCB[p][0]), "unseen")
            bad = sorted(boards[number]["defect"], key=lambda r: r[2])
            parts[side] += boards[number]["good"] + (bad if side == "pool" else bad[:1])
        pool_bad = [r for r in parts["pool"] if r[1] == "defect"]
        rng.shuffle(pool_bad)
        # At most 60 training defects come from the boards that also gave good photos: two boards hold hundreds.
        parts["pool"] = [r for r in parts["pool"] if r[1] == "good"] + pool_bad[:60]
        for number in only_bad:
            bad = sorted(boards[number]["defect"], key=lambda r: r[2])
            have = {p: sum(r[1] == "defect" for r in rows) for p, rows in parts.items()}
            if have["pool"] < PCB["pool"][1]:
                parts["pool"] += bad[:PCB["pool"][1] - have["pool"]]
            else:
                parts["field" if have["field"] < PCB["field"][1] else "unseen"].append(bad[0])
        yield dict(unit=f"pcb-{k}", droppedBothTruths=0, parts={p: arrival(rows, f"pcb-{k}:{p}") for p, rows in parts.items()})


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--concrete", type=Path, required=True, help="folder with train, test and validation, each with Negative and Positive")
    parser.add_argument("--pcb", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    for unit in (*concrete(args.concrete), *pcb(args.pcb)):
        shas = {p: {r[2] for r in rows} for p, rows in unit["parts"].items()}
        assert not (shas["pool"] & shas["field"] or shas["pool"] & shas["unseen"] or shas["field"] & shas["unseen"])
        path, text = args.out / f"{unit['unit']}.json", json.dumps(unit)
        if path.is_file() and path.read_text(encoding="utf-8") != text:
            raise SystemExit(f"{unit['unit']} already has a different plan; the splits are fixed once")
        path.write_text(text, encoding="utf-8")
        print(unit["unit"], hashlib.sha256(text.encode()).hexdigest()[:16], "both truths", unit["droppedBothTruths"],
              {p: dict(good=sum(r[1] == "good" for r in rows), defects=sum(r[1] == "defect" for r in rows),
                       parts=len({r[3] for r in rows if r[1] == "defect"}) if rows[0][3] else None)
               for p, rows in unit["parts"].items()})


if __name__ == "__main__":
    main()
