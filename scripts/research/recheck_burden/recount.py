"""Recount the prototype's tables from the per-photo files of rescore.py; the standard library is enough.

First every split is compared with the totals of the first run (prototype.json). If one differs, the differences are
listed and nothing new is printed (--anyway prints regardless). Options:
  resnet18, dinov2_s   the pass line up to 2026-12-22        resnet18-strict, dinov2_s-strict   above every training defect
  both, both-strict    pass only when both models put the photo at or above their own line of that kind
"hardest" of the first report is resnet18-strict.

  python scripts/research/recheck_burden/recount.py --files DIR [--first-run prototype.json] [--anyway]
"""
import argparse
import csv
import gzip
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[3] / "backend/api/v2"))
from sequential_gate import needed  # noqa: E402

TARGET, REJECT, AUDIT, FLOOR = .05, .60, .05, 30
OPTIONS = {"resnet18": (("resnet18",), "former"), "resnet18-strict": (("resnet18",), "strict"),
           "dinov2_s": (("dinov2_s",), "former"), "dinov2_s-strict": (("dinov2_s",), "strict"),
           "both": (("resnet18", "dinov2_s"), "former"), "both-strict": (("resnet18", "dinov2_s"), "strict")}
FIRST_RUN = {"resnet18": "resnet18", "hardest": "resnet18-strict", "dinov2_s": "dinov2_s", "both": "both"}
FAMILIES = (("VisA 12", lambda u: u.startswith("visa-") and u != "visa-pooled"), ("VisA pooled", lambda u: u == "visa-pooled"),
            ("DAGM 10", lambda u: u.startswith("dagm-class") and not u.endswith("-ev")),
            ("DAGM 7-10, more evidence", lambda u: u.endswith("-ev")), ("DAGM pooled", lambda u: u == "dagm-pooled"),
            ("PCB", lambda u: u == "pcb-ind"), ("private-a", lambda u: u.startswith("private-a")),
            ("private-c", lambda u: u == "private-c"))


def read(folder):
    """{(unit, seed, curve): (lines, {part: [(is good, scores)]})}"""
    fits = {}
    for file in sorted(folder.glob("lines-*.csv")):
        with file.open(encoding="utf-8") as stream:
            for row in csv.DictReader(stream):
                fit = fits.setdefault((row["unit"], int(row["seed"]), row["curve"]), (dict(), defaultdict(list)))
                fit[0][row["backbone"]] = {k: float(row[k]) for k in ("fitDefects", "former", "strict")}
    for file in sorted(folder.glob("photos-*.csv.gz")):
        with gzip.open(file, "rt", encoding="utf-8") as stream:
            for row in csv.DictReader(stream):
                fits[row["unit"], int(row["seed"]), row["curve"]][1][row["part"]].append(
                    (row["truth"] == "good", {k: float(row[k]) for k in ("resnet18", "dinov2_s")}))
    return {key: fit for key, fit in fits.items() if fit[1]}


def count(lines, parts, option):
    """What one option does in one split; the reject rule and "called good" follow the first model, as in the product."""
    models, kind = OPTIONS[option]

    def passes(scores):
        return all(scores[m] >= lines[m][kind] for m in models)

    def misses(rows):
        return sum(passes(s) for good, s in rows if not good)
    main = models[0]
    b = parts["b"]
    good, bad = [s for g, s in b if g], [s for g, s in b if not g]
    # A model without a pass line (written above 1) agrees to nothing and collects no field evidence in the product.
    out = dict(line=all(lines[m][kind] <= 1 for m in models), b=dict(good=len(good), defects=len(bad), goodPassed=sum(map(passes, good)), missed=sum(map(passes, bad)),
                      goodRejected=sum(not passes(s) and round(1 - s[main], 4) >= REJECT for s in good),
                      defectRejected=sum(not passes(s) and round(1 - s[main], 4) >= REJECT for s in bad)))
    out["b"].update(goodReview=len(good) - out["b"]["goodPassed"] - out["b"]["goodRejected"],
                    defectReview=len(bad) - out["b"]["missed"] - out["b"]["defectRejected"])
    if "half1" in parts or "half2" in parts:
        halves = [dict(defects=sum(not g for g, _ in parts[h]), missed=misses(parts[h]),
                       calledGood=sum(not g and s[main] >= .5 for g, s in parts[h])) for h in ("half1", "half2")]
        facts = max(halves, key=lambda h: h["defects"])
        n, m = sum(not g for g, _ in parts["a"]), misses(parts["a"])
        lacking = needed(m, n, TARGET)
        out.update(facts=facts, field=dict(defects=n, missed=m, needed=lacking), fieldMet=lacking == 0,
                   stored={"product": facts["defects"] >= FLOOR and not facts["missed"] and not facts["calledGood"],
                           "pass-line": facts["defects"] >= FLOOR and not facts["missed"], "none": True})
    return out


def compare(fits, first_run):
    """Every split of the first run against the recount; returns (splits compared, differences, splits not recounted)."""
    body, same, different, absent = json.loads(first_run.read_text(encoding="utf-8")), 0, [], 0
    for row in body["results"] + body["learning"]:
        key = row["unit"], row["seed"], str(row["defects"]) if "defects" in row else ""
        if key not in fits:
            absent += 1
            continue
        new = count(*fits[key], FIRST_RUN[row["option"]])
        old = {k: row[k] for k in ("facts", "field", "fieldMet", "stored") if k in row}
        old["b"] = {k: v for k, v in row["b"].items() if k != "audit"}
        new = {k: new[k] for k in old}
        if new == old:
            same += 1
        else:
            different.append((*key, row["option"], {k: (old[k], new[k]) for k in old if old[k] != new[k]}))
    return same, different, absent


def share(n, m):
    return f"{100 * n / m:.1f}%" if m else "-"


def tables(fits):
    done = {o: {k: count(*fit, o) for k, fit in fits.items() if not k[2]} for o in OPTIONS}
    seeds = sorted({k[1] for k in fits})
    print("\n## splits that meet the prototype's conditions, of those with at least 97 defects in batch a (no pass line = not met)\noption|stored rule|splits|met|met with a miss|missed|good passed|worst|left out for want of a line")
    for option, rows in done.items():
        able = {k: r for k, r in rows.items() if r["field"]["defects"] >= 97}
        for rule in ("product", "pass-line", "none"):
            every = [k for k, r in able.items() if r["fieldMet"] and r["stored"][rule]]
            opened = {k: able[k]["b"] for k in every if able[k]["line"]}
            worst = max(opened, key=lambda k: opened[k]["missed"] / opened[k]["defects"], default=None)
            total = [sum(b[k] for b in opened.values()) for k in ("missed", "defects", "goodPassed", "good")]
            print(option, rule, len(able), len(opened), sum(b["missed"] > 0 for b in opened.values()), f"{total[0]}/{total[1]}",
                  f"{total[2]}/{total[3]} = {share(*total[2:])}",
                  f"{worst[0]} {opened[worst]['missed']}/{opened[worst]['defects']}" if worst else "-", len(every) - len(opened), sep="|")
    print("\n## stored rule at the pass line: per unit, splits in seed order (- = not met)\nunit|option|met|good passed %|missed")
    for unit in sorted({k[0] for k, r in done["both"].items() if r["field"]["defects"] >= 97}):
        for option, rows in done.items():
            cells = [rows.get((unit, s, "")) for s in seeds]
            opened = [r["b"] if r and r["line"] and r["fieldMet"] and r["stored"]["pass-line"] else None for r in cells]
            print(unit, option, f"{sum(x is not None for x in opened)}/{len(cells)}",
                  ", ".join("-" if x is None else f"{100 * x['goodPassed'] / x['good']:.1f}" for x in opened),
                  ", ".join("-" if x is None else str(x["missed"]) for x in opened), sep="|")
    print("\n## gate assumed open: per family, splits in seed order\nfamily|option|good|defects|good passed %|missed")
    for name, member in FAMILIES:
        for option, rows in done.items():
            totals = []
            for s in seeds:
                own = [r["b"] for k, r in rows.items() if k[1] == s and member(k[0])]
                totals.append([sum(b[k] for b in own) for k in ("goodPassed", "good", "missed", "defects")])
            if totals and totals[0][1]:
                print(name, option, totals[0][1], totals[0][3], ", ".join(f"{100 * t[0] / t[1]:.1f}" if t[1] else "-" for t in totals),
                      ", ".join(str(t[2]) for t in totals), sep="|")
    curves = defaultdict(list)
    for (unit, _, curve), fit in fits.items():
        if curve and (unit.endswith("pooled") or unit == "pcb-ind"):
            for option in OPTIONS:
                curves[unit, option, int(curve)].append(count(*fit, option)["b"])
    if curves:
        print("\n## learning curve: mean over the seeds\nunit|option|defects|good passed %|missed %")
        for (unit, option, n), rows in sorted(curves.items()):
            print(unit, option, n, *(f"{sum(100 * r[a] / r[b] for r in rows) / len(rows):.2f}"
                                     for a, b in (("goodPassed", "good"), ("missed", "defects"))), sep="|")


def boards(folder, plan):
    """PCB: held-out defects whose file number also occurs among the photos the model was fitted on, and the others."""
    number = {sha: Path(path).name.split("_")[0] for rows in json.loads(plan.read_text(encoding="utf-8"))["parts"].values()
              for path, _, sha in rows}
    lines, seen, held = {}, defaultdict(set), defaultdict(list)
    for file in sorted(folder.glob("lines-*.csv")):
        with file.open(encoding="utf-8") as stream:
            lines.update({(row["seed"], row["backbone"]): row for row in csv.DictReader(stream)
                          if row["unit"] == plan.stem and not row["curve"]})
    for file in sorted(folder.glob("photos-*.csv.gz")):
        with gzip.open(file, "rt", encoding="utf-8") as stream:
            for row in csv.DictReader(stream):
                if row["unit"] == plan.stem and not row["curve"]:
                    if row["part"] == "fit":
                        seen[row["seed"]].add(number[row["sha"]])
                    elif row["part"] == "b" and row["truth"] == "defect":
                        held[row["seed"]].append(row)
    print("\n## PCB: held-out defects by whether their file number was in the fit, splits in seed order\noption|number seen: missed|number new: missed")
    for option, (models, kind) in OPTIONS.items():
        cells = {True: [], False: []}
        for seed, rows in sorted(held.items()):
            for known, out in cells.items():
                own = [row for row in rows if (number[row["sha"]] in seen[seed]) == known]
                out.append(f"{sum(all(float(row[m]) >= float(lines[seed, m][kind]) for m in models) for row in own)}/{len(own)}")
        print(option, ", ".join(cells[True]), ", ".join(cells[False]), sep="|")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--files", type=Path, required=True)
    parser.add_argument("--first-run", type=Path)
    parser.add_argument("--pcb-plan", type=Path, help="plans/pcb-ind.json: also split the PCB misses by board number")
    parser.add_argument("--anyway", action="store_true")
    args = parser.parse_args()
    found = read(args.files)
    if args.first_run:
        same, different, absent = compare(found, args.first_run)
        print(f"first run: {same} option-splits identical, {len(different)} different, {absent} not recounted yet")
        for row in different:
            print("different", *row, sep="|")
        if different and not args.anyway:
            raise SystemExit("The recount does not reproduce the first run; nothing new is printed.")
    tables(found)
    if args.pcb_plan:
        boards(args.files, args.pcb_plan)
