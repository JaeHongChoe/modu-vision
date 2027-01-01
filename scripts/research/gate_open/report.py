"""Print the tables of the gate-opening report from the stored summaries. Counts only.

  python scripts/research/gate_open/report.py OUT-DIR

First-pass yield: parts that left as a pass with no person involved, of all inspected parts. A photo the sample check sent
to a person is not a first pass, because the product gives it to a person.
"""
import json
import sys
from math import exp, lgamma, log, log1p
from pathlib import Path

ORDER = ("concrete-0", "concrete-1", "concrete-lots", "pcb-0", "pcb-1", "pcb-2")


def exact(k, n):
    """Two-sided 95% Clopper-Pearson limits by bisection on the binomial distribution."""
    def cdf(k, p):
        return sum(exp(lgamma(n + 1) - lgamma(i + 1) - lgamma(n - i + 1) + i * log(p) + (n - i) * log1p(-p)) for i in range(k + 1))

    def solve(below):
        low, high = 0., 1.
        for _ in range(50):
            mid = (low + high) / 2
            low, high = (mid, high) if below(mid) else (low, mid)
        return low
    return (0. if k == 0 else solve(lambda p: 1 - cdf(k - 1, p) < .025), 1. if k == n else solve(lambda p: cdf(k, p) > .025))


def share(k, n):
    if not n:
        return "0/0"
    low, high = exact(k, n)
    return f"{k:,}/{n:,} = {k / n:.1%} ({low:.1%}~{high:.1%})"


def main():
    folder = Path(sys.argv[1])
    for stem in (name + suffix for name in ORDER for suffix in ("", "-test40", "-wrong2", "-wrong5", "-miss-passed", "-miss-sampled")):
        path = folder / f"{stem}.json"
        if not path.is_file():
            continue
        r = json.loads(path.read_text(encoding="utf-8"))
        test, last, field, unseen = r["testPhotos"], r["lastForecast"], r["field"], r.get("unseen") or {}
        print(f"\n## {stem}   head {r.get('head')}   seconds {r['seconds']}   peak memory {r.get('peakMemoryGB')} GB")
        print("stored evaluation", last["stored"])
        print("opened", json.dumps({k: {x: v[x] for x in ("photos", "confirmedDefects", "confirmedGood")} for k, v in r["opened"].items()}),
              "| held at the end of the field stream", last["held"], last["holdReason"], last["field"])
        if test:
            print("predicted yield, good test photos:", share(test["goodPassCandidates"], test["good"]),
                  "| defects at the pass line", test["missed"], "of", test["defects"], "| pass line", test["passLine"])
        for name, t in (("field", field), ("unseen", unseen)):
            if not t.get("photos"):
                continue
            print(name, "yield, all parts:", share(t["goodPassed"] + t["defectPassed"], t["photos"]),
                  "| good parts:", share(t["goodPassed"], t["goods"]), "| defects passed:", share(t["defectPassed"], t["defects"]))
            print("   goods to a person", t["goods"] - t["goodPassed"], "| at the pass line:", t["goodsAbovePassLine"], "goods,",
                  t["defectsAbovePassLine"], "defects")
            print("   reasons", t["reasons"])
            if r.get("wrong"):
                print("   the person", t["people"])
            print("   gate over time", [(s["gate"], s["start"], s["photos"]) for s in t["stretches"]][:20])
        for step in r.get("steps", []):   # a recorded miss: miss.py
            print(f"   step '{step['name']}':", share(step["passed"], step["photos"]), "passed,", step["defects"], "defects,",
                  step["defectsPassed"], "passed | candidates held", step["candidatesHeld"], "| gate", step["gate"], "|",
                  {k: v for k, v in step.items() if k.startswith(("judged", "passed")) and k != "passed"}, step["reasons"])
        for key in ("earlierPasses", "newModel"):
            if key in r:
                print("  ", key, r[key])
        kept = r.get("kept") or {}
        print("one run | threads", r.get("threads"), kept.get("threads"), "| kept MB", round(kept.get("bytes", 0) / 1e6, 1), kept.get("failed"),
              "| second fit from the kept features", kept.get("secondFitFromKeptFeaturesEqualsModel"))
        print("   hashes", {k: v["sha256"][:16] for k, v in kept.get("files", {}).items()})
        print("evidence", {k: v for k, v in (r.get("evidence") or {}).items() if k not in ("stored", "field", "fastest")}, "| at the end", r.get("atTheEnd"))


if __name__ == "__main__":
    main()
