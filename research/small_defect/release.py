"""Build an aggregate-only candidate release from the registered validation cells."""
import argparse
import json
from pathlib import Path
from statistics import median


CELLS = [f"H3-{seed}-{budget}" for budget in (300, 1000) for seed in (41, 42, 43)]


def measures(result):
    counts = result["counts"]
    return (
        result["area"][0][0],
        counts["defect"] - counts.get("flagged_defect", 0),
        counts["empty"] - counts.get("passed_empty", 0),
    )


def select(baseline, candidates):
    order = []
    for method, results in candidates.items():
        changes = [
            [new - old for old, new in zip(measures(base), measures(candidate), strict=True)]
            for base, candidate in zip(baseline, results, strict=True)
        ]
        positive = sum(small > 0 and miss <= 0 for small, miss, _ in changes)
        if positive:
            small, miss, alarm = [median(values) for values in zip(*changes, strict=True)]
            order.append((-positive, miss, -small, alarm,
                          median(result["seconds_p50"] for result in results), method))
    return min(order)[-1] if order else None


def multires_measures(result):
    small, missed, alarms = measures(result)
    large = sum(hit for hit, _ in result["area"][1:])
    return small, large, missed, alarms


def select_multires(baseline, candidates):
    order = []
    for method, results in candidates.items():
        changes = [
            [new - old for old, new in zip(multires_measures(base), multires_measures(candidate), strict=True)]
            for base, candidate in zip(baseline, results, strict=True)
        ]
        positive = sum(small > 0 and large >= 0 and miss <= 0 for small, large, miss, _ in changes)
        small, large, miss, alarm = [median(values) for values in zip(*changes, strict=True)]
        order.append((-positive, miss, -large, -small, alarm,
                      median(result["seconds_p50"] for result in results), method))
    return min(order)[-1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("baseline_release", type=Path)
    parser.add_argument("methods", nargs="+", choices=("B", "D", "M", "T"))
    args = parser.parse_args()
    multires = set(args.methods) == {"M", "T"} and len(args.methods) == 2
    if not multires and {"M", "T"}.intersection(args.methods):
        parser.error("Register both multiresolution candidates together")
    historical = json.loads(args.baseline_release.read_text(encoding="utf-8"))
    base = [historical[cell] for cell in CELLS]
    release = {
        f"A-{cell}": {key: record[key] for key in ("threshold", "sha256")} | {"method": "A"}
        for cell, record in zip(CELLS, base, strict=True)
    }
    candidates = {}
    for method in args.methods:
        results = []
        for cell, historic in zip(CELLS, base, strict=True):
            directory = args.root / method / cell
            if (directory / "test-opened").exists():
                raise ValueError("Candidate test evaluation already started")
            result = json.loads((directory / "val.json").read_text(encoding="utf-8"))
            for key in ("photos", "objects", "defect", "empty"):
                if result["counts"][key] != historic["counts"][key]:
                    raise ValueError("Candidate validation fold differs from baseline")
            if [b[1] for b in result["area"]] != [b[1] for b in historic["area"]]:
                raise ValueError("Candidate validation area denominators differ")
            if result["method"] != method or (method in ("D", "M") and result["sha256"] != historic["sha256"]):
                raise ValueError("Candidate method or checkpoint differs from the registration")
            results.append(result)
            release[f"{method}-{cell}"] = {
                key: result[key] for key in (
                    "threshold", "sha256", "method", "area", "counts",
                    "seconds_p50", "seconds_p95", "peak_reserved_bytes",
                )
            }
        candidates[method] = results
    release["validation_choice"] = (select_multires if multires else select)(base, candidates)
    print(json.dumps(release, indent=2))


if __name__ == "__main__":
    main()
