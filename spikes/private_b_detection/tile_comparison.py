"""Compare two saved runs at their own FP≤3 research-grid operating points."""
import argparse
from collections import defaultdict
import json
from pathlib import Path

import numpy as np

from .metrics import operating_points, prepare, strict_hits
from .run import read_json


def summarize(reference, candidate):
    files = sorted(path.relative_to(reference) for path in reference.glob("*/pred-*.json"))
    if not files or set(files) != {p.relative_to(candidate) for p in candidate.glob("*/pred-*.json")}:
        raise ValueError("The runs have different evaluation splits")
    paired = []
    for path in files:
        for before, after in zip(read_json(reference/path), read_json(candidate/path), strict=True):
            if any(before[k] != after[k] for k in ("group", "size", "truth")):
                raise ValueError("Expected identical photos, ordering and truth")
            paired.append((prepare(before, 1280), prepare(after, 1280)))
    thresholds = [operating_points(rows, grid=True)[3] for rows in zip(*paired)]
    # Columns are numerator differences, followed by their paired denominators.
    labels = ("pointing", "below16", "below32", "iou50")
    by_group = defaultdict(lambda: np.zeros((2, len(labels)), dtype=int))
    for before, after in paired:
        delta = by_group[before.group]
        for sign, row, threshold in zip((-1, 1), (before, after), thresholds, strict=True):
            hits = row.first_hits >= threshold
            selected = np.count_nonzero(row.scores >= threshold)
            delta[0] += sign * np.array((hits.sum(), hits[row.size_bins == 0].sum(),
                                         hits[row.size_bins < 2].sum(),
                                         strict_hits(row.overlaps[:selected], .5)))
        delta[1] += (len(before.first_hits), np.sum(before.size_bins == 0),
                     np.sum(before.size_bins < 2), len(before.first_hits))
    counts = np.stack(list(by_group.values()))
    rng = np.random.default_rng(472)
    n = len(counts)
    sample = np.einsum("sg,gij->sij", rng.multinomial(n, np.full(n, 1/n), size=2000), counts)
    totals = counts.sum(axis=0)
    result = dict(thresholds=thresholds)
    for index, name in enumerate(labels):
        valid = sample[:, 1, index] > 0
        result[name] = dict(delta=totals[0, index] / totals[1, index],
                            interval=np.quantile(sample[valid, 0, index]/sample[valid, 1, index],
                                                 [.025, .975]).tolist())
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    print(json.dumps(summarize(args.reference, args.candidate)))
