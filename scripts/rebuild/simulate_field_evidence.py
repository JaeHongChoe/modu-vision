"""Replay VisA test scores in a fixed random order, once per photo."""
import argparse
import json
import random
from pathlib import Path

from scipy.stats import beta


def replay(stream, starting):
    rng = random.Random(20261203)
    rng.shuffle(stream)
    n, k = starting
    opened = None
    held = True
    audit = caught = missed = reviewed = 0
    for i, (truth, passed) in enumerate(stream, 1):
        selected = opened is not None and rng.random() < .05
        if held or selected:
            reviewed += 1
        if selected:
            audit += 1
            caught += truth and not passed
            missed += truth and passed
        if truth and (opened is None or selected):
            n += 1
            k += passed
        held = not n or k == n or beta.ppf(.95, k+1, n-k) > .05
        if opened is None and not held:
            opened = i
    audit_bound = beta.ppf(.95, missed+1, caught) if caught else 1 if missed else None
    return len(stream), opened, reviewed, n, k, audit, caught, missed, audit_bound


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("gate12", type=Path)
    args = parser.parse_args()

    for folder in sorted(args.gate12.glob("*/resnet18")):
        facts = json.loads((folder/"summary.json").read_text(encoding="utf-8"))["policy"]
        scores = json.loads((folder/"scores.json").read_text(encoding="utf-8"))
        threshold = facts["effectiveThreshold"]
        if facts["reason"] == "no_training_pass_cutoff":
            print(folder.parent.name, "no cutoff")
            continue
        stream = [(truth != "ok", pred == "ok" and score >= threshold) for truth, pred, score in scores["test"]]
        print(folder.parent.name, replay(stream, (facts["independentDefects"], facts["independentMisses"])))
    # Stored release curve includes the complete unheld test confusion counts at
    # exactly the same frozen cutoff as the nested 12-defect validation cohort.
    curve = json.loads((args.gate12.parent / "qualified-cutoff/release-curve.json").read_text(encoding="utf-8"))
    initial = next(row["policy"] for row in curve if row["n"] == 12)
    released = next(row for row in curve if not row["policy"]["reviewAllNormal"])
    assert released["policy"]["effectiveThreshold"] == initial["effectiveThreshold"]
    c = released["test"]
    stream = ([(True, True)] * c["missed"] + [(True, False)] * (c["defects"] - c["missed"])
              + [(False, False)] * (c["rejected"] + c["reviewGood"])
              + [(False, True)] * (c["good"] - c["rejected"] - c["reviewGood"]))
    print("12-category", replay(stream, (initial["independentDefects"], initial["independentMisses"])))


if __name__ == "__main__":
    main()
