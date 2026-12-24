"""Independent tally of a detection run: photo-level verdicts vs. the held-out truth, box recall at IoU 0.5,
and the same figures the product's evaluation screen reports. Aggregates only."""
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from xc_analyze import fmt  # noqa: E402


def iou(a, b):
    ax2, ay2, bx2, by2 = a[0] + a[2], a[1] + a[3], b[0] + b[2], b[1] + b[3]
    iw = max(0, min(ax2, bx2) - max(a[0], b[0]))
    ih = max(0, min(ay2, by2) - max(a[1], b[1]))
    inter = iw * ih
    u = a[2] * a[3] + b[2] * b[3] - inter
    return inter / u if u > 0 else 0.0


def pick(run, base):
    return next(Path(run).glob(f"*-{base}.json"))


def main(run, names_yaml=None, min_conf=0.0):
    truth = json.loads((Path(run) / "truth.json").read_text(encoding="utf-8"))
    rows = json.loads(pick(run, "inspect-rows").read_text(encoding="utf-8"))["items"]
    status = json.loads(pick(run, "inspect-status").read_text(encoding="utf-8"))
    t = Counter()
    hit = total = fp = nbox = 0
    classes = None
    if names_yaml:
        import yaml
        classes = {int(k): v for k, v in yaml.safe_load(open(names_yaml, encoding="utf-8"))["names"].items()}
    for r in rows:
        tr = truth.get(r["name"])
        has = bool(tr)
        t[("defect" if has else "empty", r["verdict"])] += 1
        W, H = r.get("width"), r.get("height")
        preds = [b for b in r.get("boxes", []) if b["confidence"] >= min_conf]
        nbox += len(preds)
        used = set()
        for g in (tr or []):
            total += 1
            gb = ((g[1] - g[3] / 2) * W, (g[2] - g[4] / 2) * H, g[3] * W, g[4] * H)
            best, bi = 0, None
            for i, p in enumerate(preds):
                if i in used:
                    continue
                if classes and classes.get(g[0]) != p["cls"]:
                    continue
                v = iou(gb, (p["x"], p["y"], p["w"], p["h"]))
                if v > best:
                    best, bi = v, i
            if best >= 0.5:
                hit += 1
                used.add(bi)
        fp += len(preds) - len(used)
    nd = sum(v for (k, _), v in t.items() if k == "defect")
    ne = sum(v for (k, _), v in t.items() if k == "empty")
    print("held-out defect photos", nd, "empty photos", ne, "rows", len(rows))
    print("truth x verdict:", dict(t))
    print("MISS (defect photo passed):", fmt(t[("defect", "OK")], nd))
    print("defect photo NG:", fmt(t[("defect", "NG")], nd), "| REVIEW:", fmt(t[("defect", "REVIEW")], nd))
    print("OVER-REJECTION (empty photo NG):", fmt(t[("empty", "NG")], ne), "| empty REVIEW:", fmt(t[("empty", "REVIEW")], ne), "| empty OK:", fmt(t[("empty", "OK")], ne))
    print(f"box recall @IoU0.5 (class-matched, conf>={min_conf}):", fmt(hit, total), "| boxes returned:", nbox, "| unmatched boxes:", fp, f"({fp/len(rows):.1f}/photo)")
    print("product status counts:", status.get("counts"), "reviewCount:", status.get("reviewCount"), "total", status.get("total"), "trial:", status.get("trial"))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None, float(sys.argv[3]) if len(sys.argv) > 3 else 0.0)
