"""Compare validation-only candidate rankings and emit compact held-out results."""

import argparse
import json
from collections import defaultdict
from pathlib import Path


def winners(candidates):
    def rank(candidate, interventions):
        stats = candidate["policy"]["counts"]
        common = stats["missed"]
        if interventions:
            return common, stats["review"] + stats["rejected"]
        return common, stats["review"], stats["rejected"]

    def best(interventions):
        optimum = min(rank(c, interventions) for c in candidates)
        return sorted(c["preset"] for c in candidates if rank(c, interventions) == optimum)
    return dict(interventions=best(True), existing=best(False))


def read(root):
    groups = defaultdict(list)
    for p in sorted(root.glob("*/*/summary.json")):
        summary = json.loads(p.read_text(encoding="utf-8"))
        groups[summary["category"]].append(summary)
    return {category: dict(selection=winners(rows), runs=rows) for category, rows in groups.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    print(json.dumps(read(args.root), ensure_ascii=False, indent=2))
