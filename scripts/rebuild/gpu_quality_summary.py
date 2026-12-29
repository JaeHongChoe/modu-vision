"""Aggregate the fixed VisA split runs. A repeated photo counts once per seed."""
from collections import defaultdict
import json
import os
from pathlib import Path
from statistics import mean


def total(rows, *, good_only=False):
    answer = {key: sum(row[key] for row in rows) for key in ("defects", "good", "missed", "rejected", "review")}
    if good_only:  # no automatic reject is possible without defect calibration
        assert not answer["rejected"]
        answer["goodPass"] = answer["good"] + answer["defects"] - answer["review"] - answer["missed"]
    if "auc" in rows[0]:
        answer["auc"] = round(mean(row["auc"] for row in rows), 5)
    return answer


def summary(root):
    cells = defaultdict(list)
    for path in sorted(root.glob("*/*/*/result.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        cells[record["method"], record["seed"]].append(record)
    by_item = defaultdict(list)
    held = defaultdict(list)
    for method, seeds in (("classification", (472, 473, 474)), ("reference", (41, 42, 43))):
        for seed in seeds:
            rows = cells[method, seed]
            assert len(rows) == len({r["category"] for r in rows}) == 12, (method, seed)
            facts = total(rows)
            print(method, seed, facts)
            assert (facts["defects"], facts["good"]) == ((480, 3848) if method == "classification" else (1200, 962))
            if method == "classification":
                continue
            print("1cls model", seed, total([r["modelOnly"] for r in rows]))
            points = [r["intersection"] for r in rows]
            print("intersection", seed, round(mean(r["auc"] for r in points), 5))
            for key in ("normalOnly", "normalField", "calibrated", "calibratedField"):
                print(key, seed, total([point[key] for point in points], good_only=key.startswith("normal")))
            for row in rows:
                by_item[row["category"]].append(row["intersection"]["normalOnly"])
                held[row["category"]].append(row["intersection"]["normalField"])
    for category, group in by_item.items():
        print("ITEM", category, [r["missed"] for r in group], total(group, good_only=True), total(held[category], good_only=True))
    print("ALL", total(sum(by_item.values(), []), good_only=True), total(sum(held.values(), []), good_only=True))
    wide = sorted((root.parent / "wide/quality/reference").glob("*/41/result.json"))
    if wide:
        candidates, field, scores = [], [], []
        for path in wide:
            row = json.loads(path.read_text(encoding="utf-8"))
            assert row["backbone"] == "wide_resnet50_2.racm_in1k" and row["seed"] == 41
            candidates.append(row["intersection"]["normalOnly"])
            field.append(row["intersection"]["normalField"])
            scores.append(row["auc"])
            print("WIDE", row["category"], row["mode"], row["size"], row["budget"],
                  total(candidates[-1:], good_only=True), total(field[-1:], good_only=True))
        print("TOTAL", len(wide), round(mean(scores), 5), total(candidates, good_only=True), total(field, good_only=True))


if __name__ == "__main__":
    summary(Path(os.environ["GPU_LANE_OUT"]) / "quality")
