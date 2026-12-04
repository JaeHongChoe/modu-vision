"""Class-agnostic pre-labelling FROC, with operating-point and part bootstrap summaries."""

from collections import defaultdict
from dataclasses import dataclass
import argparse
import json
from pathlib import Path

import numpy as np

BUDGETS = (1, 3, 5, 10)
GRID = np.unique(np.round(np.r_[np.linspace(.001, .05, 15), np.linspace(.05, .9, 35)], 4))
SIZE_BOUNDS = [16, 32, 64, 128]


@dataclass
class Prepared:
    group: str
    scores: np.ndarray
    overlaps: np.ndarray
    first_hits: np.ndarray
    false_scores: np.ndarray
    size_bins: np.ndarray
    overflow: float | None


def prepare(row, reference_long_edge):
    truth = np.asarray(row["truth"], dtype=float).reshape(-1, 4)
    boxes = np.asarray(row["predictions"], dtype=float).reshape(-1, 5)
    boxes = boxes[np.argsort(-boxes[:, 4], kind="stable")]
    pred = boxes[:, None, :4]
    intersections = np.maximum(
        np.minimum(pred[..., 2:], truth[:, 2:]) - np.maximum(pred[..., :2], truth[:, :2]), 0
    ).prod(axis=-1)
    t_area = (truth[:, 2:] - truth[:, :2]).prod(axis=-1)
    p_area = (boxes[:, 2:4] - boxes[:, :2]).prod(axis=-1)[:, None]
    overlaps = intersections / np.maximum(p_area + t_area - intersections, 1e-12)
    centers = (pred[..., :2] + pred[..., 2:]) / 2
    inside = ((centers >= truth[:, :2]) & (centers <= truth[:, 2:])).all(axis=-1)
    caught = (intersections > 0) & ((overlaps >= .1) | (intersections >= .5*p_area) | inside)
    scores = boxes[:, 4]
    first_hits = np.where(caught, scores[:, None], -1.).max(axis=0, initial=-1.)
    scale = min(1.0, reference_long_edge / max(row["size"]))
    return Prepared(row["group"], scores, overlaps, first_hits, scores[~caught.any(axis=1)],
                    np.digitize(np.sqrt(t_area) * scale, SIZE_BOUNDS), row.get("overflow"))


def operating_points(rows, grid=False):
    false_scores = np.sort(np.concatenate([row.false_scores for row in rows]))
    hit_scores = np.sort(np.concatenate([row.first_hits for row in rows]))
    if not grid:
        # Exclude a tied score group in full if keeping it would exceed the budget.
        return {b: (float(np.nextafter(false_scores[-b*len(rows)-1], np.inf))
                    if len(false_scores) > b*len(rows) else 0.) for b in BUDGETS}
    fps = len(false_scores) - np.searchsorted(false_scores, GRID)
    hits = len(hit_scores) - np.searchsorted(hit_scores, GRID)
    result = {}
    for budget in BUDGETS:
        eligible = np.flatnonzero(fps <= budget * len(rows))
        result[budget] = float(GRID[eligible[np.argmax(hits[eligible])]]) if eligible.size else None
    return result


def strict_hits(overlaps, minimum):
    available = np.ones(overlaps.shape[1], dtype=bool)
    count = 0
    for scores in overlaps:
        candidates = np.where(available, scores, -1)
        if candidates.size and candidates.max() >= minimum:
            available[candidates.argmax()] = False
            count += 1
    return count


def ratio(num, den):
    return num / den if den else None


def summarize(rows, thresholds, bootstrap=False):
    if any(t is None for t in thresholds):
        return None
    # 0..4 size hits, 5..9 size totals, 10..15 FP/hit-photo/clean-alarm/IoU30/IoU50/overflow.
    counts = np.zeros((len(rows), 16), dtype=int)
    box_counts = []
    groups = defaultdict(list)
    for index, (row, threshold) in enumerate(zip(rows, thresholds, strict=True)):
        groups[row.group].append(index)
        selected = int((row.scores >= threshold).sum())
        box_counts.append(selected)
        hit = row.first_hits >= threshold
        counts[index, :5] = np.bincount(row.size_bins[hit], minlength=5)
        counts[index, 5:10] = np.bincount(row.size_bins, minlength=5)
        counts[index, 10:] = [(row.false_scores >= threshold).sum(), hit.any(),
                               not hit.size and selected > 0, strict_hits(row.overlaps[:selected], .3),
                               strict_hits(row.overlaps[:selected], .5),
                               row.overflow is not None and row.overflow >= threshold]
    total = counts.sum(axis=0).tolist()
    defects = sum(row.first_hits.size > 0 for row in rows)
    ground_truth = sum(total[5:10])
    result = dict(photos=len(rows), groups=len(groups), boxes=ground_truth, defect_photos=defects,
                  hit=sum(total[:5]), recall=ratio(sum(total[:5]), ground_truth),
                  false_per_photo=total[10]/len(rows), photo_hit=ratio(total[11], defects),
                  clean_alarm=ratio(total[12], len(rows)-defects), iou30=ratio(total[13], ground_truth),
                  iou50=ratio(total[14], ground_truth), truncated_photos=total[15],
                  p50_boxes=float(np.median(box_counts)), p90_boxes=float(np.percentile(box_counts, 90)),
                  size_bins=[dict(hit=h, total=n, recall=ratio(h, n))
                             for h, n in zip(total[:5], total[5:10], strict=True)])
    if bootstrap and len(groups) >= 10:
        clustered = np.array([counts[indices, :10].sum(axis=0) for indices in groups.values()])
        rng = np.random.default_rng(472)
        weights = rng.multinomial(len(groups), np.full(len(groups), 1/len(groups)), size=2000)
        replicates = weights @ clustered
        denominator = replicates[:, 5:].sum(axis=1)
        valid = denominator > 0
        result["recall_part_bootstrap95"] = np.quantile(
            replicates[valid, :5].sum(axis=1) / denominator[valid], [.025, .975]).tolist()
    return result


def evaluate(splits, domain):
    all_rows = [row for rows in splits.values() for row in rows]
    output = {"research_grid": {}, "exact": {}, "fixed": {}}
    for key in ("research_grid", "exact"):
        for budget, threshold in operating_points(all_rows, grid=key == "research_grid").items():
            output[key][budget] = dict(threshold=threshold,
                pooled=summarize(all_rows, [threshold]*len(all_rows), bootstrap=True),
                splits={name: summarize(rows, [threshold]*len(rows)) for name, rows in splits.items()})
    has_robot_folds = domain == "robot" and set(splits) == {f"fold{i}" for i in range(4)}
    has_aps_splits = domain == "aps" and set(splits) == {"val", "test"}
    if has_robot_folds or has_aps_splits:
        assessed = splits if domain == "robot" else {"test": splits["test"]}
        fixed = {budget: {} for budget in BUDGETS}
        for name in assessed:
            calibration = [row for key, rows in splits.items() if key != name for row in rows]
            for budget, threshold in operating_points(calibration).items():
                fixed[budget][name] = threshold
        for budget, by_split in fixed.items():
            rows = [row for split in assessed.values() for row in split]
            output["fixed"][budget] = dict(thresholds=by_split,
                pooled=summarize(rows, [by_split[name] for name, segment in assessed.items()
                                        for _ in segment], bootstrap=True),
                splits={name: summarize(segment, [by_split[name]]*len(segment))
                        for name, segment in assessed.items()})
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("domain", choices=["robot", "aps"])
    parser.add_argument("run", type=Path)
    parser.add_argument("--partial", action="store_true")
    args = parser.parse_args()
    splits = {}
    for artifact in sorted(args.run.glob("*/pred-*.json")):
        name = artifact.stem.removeprefix("pred-")
        if name in splits:
            parser.error("duplicate prediction split")
        splits[name] = [prepare(row, 1280) for row in json.loads(artifact.read_text(encoding="utf-8"))]
    expected = {f"fold{i}" for i in range(4)} if args.domain == "robot" else {"val", "test"}
    if not splits or (set(splits) != expected and not args.partial):
        parser.error("missing prediction splits")
    print(json.dumps(evaluate(splits, args.domain), indent=2, allow_nan=False))
