"""Collect aggregates only; keep checkpoints and photo-level evidence on the server."""

import argparse
import json
from pathlib import Path

from spikes.getitune.dense_diagnosis import diagnose
from spikes.getitune.dense_select import job


def collect(grid, aliases):
    variants = {job(name): name for name in (
        "pretrained", "native", "large", "backbone", "long",
        "balanced", "no_mosaic", "pretrained_low_lr",
    )}
    result = []
    for path in sorted(grid.glob("*-*-*-*/models/*/aggregates.json")):
        root = path.parent
        parts = root.parents[1].name.rsplit("-", 3)
        source, task, size, seed = parts
        detail = root / "diagnosis-v3.json"
        if not detail.exists():
            detail.write_text(json.dumps(diagnose(root)))
        aggregate = json.loads(detail.read_text())
        aggregate.update(
            source=aliases.get(source, source),
            task=task,
            size=int(size),
            seed=int(seed),
            variant=variants[root.name],
        )
        result.append(aggregate)
        if variants[root.name] == "pretrained":
            fusion = root / ("frozen-fusion.json" if int(size) <= 100 else "fusion.json")
            if fusion.is_file():
                scores = json.loads(fusion.read_text())
                if (scores["defects"], scores["good"]) != (aggregate["defects"], aggregate["good"]):
                    raise ValueError("Validation denominators changed across photo scores")
                aggregate["photoScores"] = {
                    name: dict(threshold=scores["thresholds"][index],
                               sent=scores["defects"], goodSaved=scores["goodSaved"][index])
                    for index, name in enumerate(("spatial", "anomaly", "fusion"))
                }
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("grid", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--private-a-source", required=True)
    parser.add_argument("--private-b-source", required=True)
    args = parser.parse_args()
    aliases = {args.private_a_source: "private-a", args.private_b_source: "private-b"}
    args.output.write_text(json.dumps(collect(args.grid, aliases), indent=2))
