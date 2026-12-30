"""How many of the photos that the field count merges show the same part, as far as public annotations can tell.

Photos of batch a are grouped by the product's own fingerprint (at most 4 of 64 bits apart, linked in chains). Within a
group, two defect photos are called clearly different when the annotated defect cannot be the same one: no shared defect
type, an area more than 1.5 times larger, or outlines that overlap less than 50% at the best of 36 rotations after
centring. Photos that this does not separate stay together, so the number of parts is a lower limit. Identical files
were already reduced to one when the splits were made. PCB file names carry a board number, which is counted as well.

  python scripts/research/recheck_burden/lookalikes.py --plans DIR --walks DIR --out FILE
"""
import argparse
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from backend.api.v2.field_evidence import fingerprint  # noqa: E402

SIZE = 256


def components(n, linked):
    parent = list(range(n))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i in range(n):
        for j in range(i):
            if root(i) != root(j) and linked(i, j):
                parent[root(i)] = root(j)
    return [root(i) for i in range(n)]


def annotation(path):
    """(defect types, mask file) of a public defect photo, or None."""
    path = Path(path)
    if "visa" in path.parts:
        top = path.parents[3]
        if top not in TYPES:
            with (top / "image_anno.csv").open(encoding="utf-8") as stream:
                TYPES[top] = {Path(r["image"]).name: (frozenset(x.strip() for x in r["label"].split(",")), top.parent / r["mask"])
                              for r in csv.DictReader(stream) if r["mask"]}
        return TYPES[top].get(path.name)
    if "dagm" in path.parts:
        return frozenset(["defect"]), path.parent / "Label" / f"{path.stem}_label.PNG"
    return None


def outline(file):
    """Rotated copies of the centred defect mask, on one scale for all photos."""
    with Image.open(file) as image:
        mask = np.asarray(image) > 0
    mask = mask if mask.ndim == 2 else mask.any(axis=2)
    ys, xs = np.nonzero(mask)
    scale = SIZE / max(mask.shape)
    canvas = np.zeros((SIZE, SIZE), np.uint8)
    y, x = ((v - v.mean()) * scale + SIZE / 2 for v in (ys, xs))
    canvas[np.clip(y, 0, SIZE - 1).astype(int), np.clip(x, 0, SIZE - 1).astype(int)] = 255
    picture = Image.fromarray(canvas)
    return len(ys) * scale ** 2, [np.asarray(picture.rotate(a)) > 0 for a in range(0, 360, 10)]


def same_defect(one, other):
    (types, (area, turns)), (types2, (area2, turns2)) = one, other
    if not types & types2 or max(area, area2) > 1.5 * min(area, area2):
        return False
    fixed = turns2[0]
    return max((t & fixed).sum() / max(1, (t | fixed).sum()) for t in turns) >= .5


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("plans", "walks", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    TYPES, table = {}, []
    for plan in sorted(args.plans.glob("*.json")):
        unit = plan.stem
        rows = json.loads(plan.read_text(encoding="utf-8"))["parts"]["a"]
        if unit.startswith("private") or unit.endswith("-ev") or not rows:
            continue
        with ThreadPoolExecutor(4) as pool:
            prints = [int(x, 16) for x in pool.map(lambda r: fingerprint(Path(r[0]).read_bytes()), rows)]
        groups = components(len(rows), lambda i, j: (prints[i] ^ prints[j]).bit_count() <= 4)
        members = defaultdict(list)
        for i, row in enumerate(rows):
            if row[1] == "defect":
                members[groups[i]].append(i)
        merged = [m for m in members.values() if len(m) > 1]
        parts, unclear = 0, []
        for group in merged:
            notes = [annotation(rows[i][0]) for i in group]
            if None in notes:
                parts = None
                break
            with ThreadPoolExecutor(4) as pool:
                seen = list(zip([n[0] for n in notes], pool.map(lambda n: outline(n[1]), notes), strict=True))
            alike = components(len(group), lambda i, j: same_defect(seen[i], seen[j]))
            parts += len(set(alike))
            for root in {r for r, n in Counter(alike).items() if n > 1}:
                unclear.append([rows[group[i]][0] for i, r in enumerate(alike) if r == root])
        walk = args.walks / f"{unit}-classification.json"
        product = (json.loads(walk.read_text(encoding="utf-8")).get("evidence") or {}) if walk.is_file() else {}
        table.append(dict(unit=unit, defectPhotos=sum(map(len, members.values())), units=len(members), productUnits=product.get("defectUnits"),
                          mergedGroups=len(merged), mergedPhotos=sum(map(len, merged)), leastParts=parts,
                          groupsWithGoodPhotos=len({groups[i] for i, r in enumerate(rows) if r[1] == "good"} & {groups[m[0]] for m in merged}),
                          unclear=unclear))
        if unit == "pcb-ind":
            boards = Counter(re.match(r"(\d+)", Path(r[0]).name).group(1) for r in rows if r[1] == "defect")
            sides = Counter(re.match(r"(\d+_[a-z])", Path(r[0]).name).group(1) for r in rows if r[1] == "defect")
            table[-1].update(boards=len(boards), largestBoard=max(boards.values()), boardSides=len(sides))
        print({k: v for k, v in table[-1].items() if k != "unclear"}, "unclear sets", [len(u) for u in unclear], flush=True)
        args.out.write_text(json.dumps(table, ensure_ascii=False), encoding="utf-8")
