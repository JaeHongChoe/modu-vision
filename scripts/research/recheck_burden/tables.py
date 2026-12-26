"""Print the aggregate tables of the study from the walk summaries and the prototype file. Counts only.

  python scripts/research/recheck_burden/tables.py --walks DIR [--prototype FILE]
"""
import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from scipy.stats import beta

FAMILIES = ("visa-pooled", "dagm-pooled", "visa", "dagm-ev", "dagm", "pcb-ind", "private-a", "private-c")


def family(unit):
    if unit in FAMILIES:
        return unit
    return "dagm-ev" if unit.endswith("-ev") else unit.rsplit("-", 1)[0]


def interval(k, n):
    """Exact two-sided 95% interval."""
    if not n:
        return "미측정"
    low = 0. if k == 0 else beta.ppf(.025, k, n - k + 1)
    high = 1. if k == n else beta.ppf(.975, k + 1, n - k)
    return f"{k}/{n} = {100 * k / n:.1f}% ({100 * low:.1f}–{100 * high:.1f})"


def bound(k, n):
    """One-sided 95% upper bound of a rate."""
    return "미측정" if not n else f"{100 * (1. if k == n else beta.ppf(.95, k + 1, n - k)):.1f}%"


def walks(folder):
    groups = defaultdict(list)
    for path in sorted(folder.glob("*.json")):
        if path.name.endswith("-rows.json"):
            continue
        r = json.loads(path.read_text(encoding="utf-8"))
        rows = json.loads(path.with_name(path.stem + "-rows.json").read_text(encoding="utf-8"))
        groups[(family(r["unit"]), r["task"], r.get("layout", "upload"), r.get("storedRule", "product"))].append((r, rows))
    order = lambda key: (FAMILIES.index(key[0]), key[1:])   # noqa: E731
    print("## held-out batch b through the product: where every photo went")
    print("family|task|layout|stored rule|units|photos|recheck|good rechecked|good passed|good rejected|missed defects|defects rechecked|defects rejected")
    for key in sorted(groups, key=order):
        b = Counter()
        for r, _ in groups[key]:
            b.update({k: v for k, v in r["b"].items() if isinstance(v, int)})
        print(*key, len(groups[key]), b["photos"], interval(b["review"], b["photos"]), interval(b["goodReview"], b["good"]),
              b["goodPassed"], b["goodRejected"], interval(b["defectPassed"], b["defects"]), b["defectReview"], b["defectRejected"], sep="|")
    print("\n## batch b: the product's own reason for every photo that did not pass")
    print("family|task|layout|stored rule|truth|reason=count ...")
    for key in sorted(groups, key=order):
        for truth in ("good", "defect"):
            c = Counter()
            for _, rows in groups[key]:
                for row in rows["b"]:
                    if row["truth"] == truth and row["verdict"] != "OK":
                        c["automatic reject" if row["verdict"] == "NG" else row["reason"] or "REVIEW WITHOUT REASON"] += 1
            print(*key, truth, " ".join(f"{k}={v}" for k, v in c.most_common()), sep="|")
    print("\n## what the score alone would pass (wouldPass recorded by the product on batch b)")
    print("family|task|layout|stored rule|good at or above the cutoff|defects at or above the cutoff|bound|the same over models with a pass line|not recorded: good, defects")
    for key in sorted(groups, key=order):
        n = Counter()
        for _, rows in groups[key]:
            for row in rows["b"]:
                n[row["truth"]] += 1
                n[row["truth"], "pass"] += bool(row["wouldPass"])
                n[row["truth"], "unknown"] += row["wouldPass"] is None
        print(*key, interval(n["good", "pass"], n["good"]), interval(n["defect", "pass"], n["defect"]),
              bound(n["defect", "pass"], n["defect"]),
              *(interval(n[t, "pass"], n[t] - n[t, "unknown"]) for t in ("good", "defect")),
              f"{n['good', 'unknown']}, {n['defect', 'unknown']}", sep="|")
    print("\n## evidence after every photo of batch a was confirmed")
    print("unit|layout|stored rule|cutoff|method|stored defects|missed|called good|stored met|confirmed defect photos|units counted|most defect photos in one unit|field evidence: defects|field missed|needed|field met|defects to add|train s|total s")
    for key in sorted(groups, key=order):
        for r, _ in groups[key]:
            e, s, p = r.get("evidence") or {}, r["forecast"]["stored"] or {}, r["model"]["policy"]
            f = e.get("field") or {}
            t = p.get("trainingCutoff") or {}
            print(r["unit"], *key[2:], p.get("effectiveThreshold"), t.get("cutoffMethod"), s.get("defects"), s.get("missed"),
                  s.get("misclassifiedDefects"), s.get("met"), e.get("confirmedDefectPhotos"), e.get("defectUnits"),
                  e.get("largestDefectUnit"), f.get("confirmed") if t and p.get("reason") != "no_training_pass_cutoff" else "no line", f.get("missed"), f.get("needed"), f.get("met"),
                  r["forecast"].get("defectPhotosToAdd"), r["seconds"].get("train"), sum(r["seconds"].values()), sep="|")


def share(rows, key="b"):
    n = Counter()
    for r in rows:
        n.update(r[key])
    return n


def summary(rows):
    n = share(rows)
    return [interval(n["goodPassed"], n["good"]), n["goodRejected"], interval(n["missed"], n["defects"]), bound(n["missed"], n["defects"])]


def lineless(results):
    """(unit, seed, option) of the splits without a pass line. The prototype wrote a line above 1 there, so nothing
    passed and every field defect counted as caught; the product counts no field evidence at all in that case."""
    none = {(r["unit"], r["seed"], r["option"]) for r in results if (r["cutoff"] or 0) > 1}
    return none | {(u, s, "both") for u, s, o in none if o in ("resnet18", "dinov2_s")}


def prototype(path):
    body = json.loads(path.read_text(encoding="utf-8"))
    results, learning = body["results"], body["learning"]
    head = [r for r in results if r["seed"] == 0]
    options = ("resnet18", "hardest", "dinov2_s", "both")
    none = lineless(results)
    print("\n## prototype, seed 0, batch b, if the gate were already open: what the score allows")
    print("family|option|units|good passed|good rejected|missed defects|bound|missed over other seeds (each of the 4)|good passed % over all 5 seeds")
    for fam in FAMILIES:
        for option in options:
            rows = [r for r in head if family(r["unit"]) == fam and r["option"] == option]
            if not rows:
                continue
            seeds = sorted({r["seed"] for r in results if family(r["unit"]) == fam})
            by = [share([r for r in results if family(r["unit"]) == fam and r["option"] == option and r["seed"] == s]) for s in seeds]
            print(fam, option, len(rows), *summary(rows), [b["missed"] for b in by[1:]],
                  "–".join(f"{x:.0f}" for x in (min(100 * b["goodPassed"] / b["good"] for b in by), max(100 * b["goodPassed"] / b["good"] for b in by))), sep="|")
    print("\n## prototype: splits that meet its conditions after batch a with one part per photo (all 5 seeds), and what batch b then gave")
    print("splits without a pass line are left out: they meet nothing")
    print("option|stored rule|fits with >=97 defects in a|met|met with a miss|missed in them|worst splits|good passed in them|left out for want of a line")
    met = {}
    for option in options:
        for stored in ("product", "pass-line", "none"):
            rows = [r for r in results if r["option"] == option and r["field"]["defects"] >= 97]
            every = [r for r in rows if r["fieldMet"] and r["stored"][stored]]
            opened = [r for r in every if (r["unit"], r["seed"], option) not in none]
            met[option, stored] = {(r["unit"], r["seed"]): r for r in opened}
            n = share(opened)
            top = max((r["b"]["missed"] / r["b"]["defects"] for r in opened), default=0)
            worst = sorted({f"{r['unit']} {r['b']['missed']}/{r['b']['defects']}" for r in opened
                            if top and r["b"]["missed"] / r["b"]["defects"] == top})
            print(option, stored, len(rows), len(opened), sum(r["b"]["missed"] > 0 for r in opened),
                  interval(n["missed"], n["defects"]), ", ".join(worst) or "-", interval(n["goodPassed"], n["good"]),
                  ", ".join(f"{r['unit']} {r['seed']}" for r in every if r not in opened) or "-", sep="|")
    print("\n## prototype: what each relaxation adds to the splits that already met the stricter rule\noption|from|to|added|with a miss|missed in them")
    for option in options:
        for before, after in (("product", "pass-line"), ("pass-line", "none")):
            added = [r for k, r in met[option, after].items() if k not in met[option, before]]
            n = share(added)
            print(option, before, after, len(added), sum(r["b"]["missed"] > 0 for r in added), interval(n["missed"], n["defects"]), sep="|")
    print("\n## prototype: the former and the strict line on the same splits, no other condition (splits in seed order)\nunit|line|cutoff|missed|good candidates")
    for unit in ("visa-pooled", "dagm-pooled", "pcb-ind"):
        for option in ("resnet18", "hardest"):
            rows = sorted((r for r in results if r["unit"] == unit and r["option"] == option), key=lambda r: r["seed"])
            print(unit, option, [r["cutoff"] for r in rows], [r["b"]["missed"] for r in rows],
                  [r["b"]["goodPassed"] for r in rows], interval(share(rows)["goodPassed"], share(rows)["good"]), sep="|")
    print("\n## prototype: units that open per seed 0")
    for r in head:
        if r["option"] in options and r["field"]["defects"] >= 97:
            print(r["unit"], r["option"], r["facts"], r["field"], "meets:", [k for k, v in r["stored"].items() if v and r["fieldMet"] and (r["unit"], r["seed"], r["option"]) not in none],
                  "b good passed", f"{r['b']['goodPassed']}/{r['b']['good']}", "missed", f"{r['b']['missed']}/{r['b']['defects']}")
    print("\n## stored rule over all fits: how often each clause refuses")
    rows = [r for r in results if r["option"] == "resnet18"]
    enough = [r for r in rows if r["facts"]["defects"] >= 30]
    field = {(r["unit"], r["seed"]) for r in rows if r["field"]["defects"] >= 97}
    print("splits both here and in the field table above:", sum((r["unit"], r["seed"]) in field for r in enough), "of", len(enough), "and", len(field))
    print("fits", len(rows), "with 30 defects in one half", len(enough), "of these: a defect above the cutoff",
          sum(r["facts"]["missed"] > 0 for r in enough), "only called good below it",
          sum(not r["facts"]["missed"] and r["facts"]["calledGood"] > 0 for r in enough), "met", sum(r["stored"]["product"] for r in enough))
    print("\n## learning curve: labelled defects used for training -> good passed / defects missed on b (mean over the seeds)")
    print("family|option|defects|good passed %|min–max over seeds|missed %|worst seed missed")
    for fam in FAMILIES:
        for option in ("resnet18", "dinov2_s", "both"):
            for n in sorted({r["defects"] for r in learning if family(r["unit"]) == fam}):
                rows = [r for r in learning if family(r["unit"]) == fam and r["option"] == option and r["defects"] == n]
                by = [share([r for r in rows if r["seed"] == s]) for s in sorted({r["seed"] for r in rows})]
                g = [100 * b["goodPassed"] / b["good"] for b in by]
                m = [100 * b["missed"] / b["defects"] for b in by]
                print(fam, option, n, f"{sum(g) / len(g):.1f}", f"{min(g):.0f}–{max(g):.0f}", f"{sum(m) / len(m):.2f}", f"{max(m):.1f}", sep="|")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--walks", type=Path, required=True)
    parser.add_argument("--prototype", type=Path)
    args = parser.parse_args()
    walks(args.walks)
    if args.prototype:
        prototype(args.prototype)
