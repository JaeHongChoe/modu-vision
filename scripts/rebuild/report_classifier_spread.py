"""Compare the same five training seeds on a fixed VisA development split."""
import argparse
import json
from pathlib import Path
from statistics import mean


def summarize(root):
    for category in ("macaroni1", "cashew", "pipe_fryum"):
        folder = root / category / "fast"
        runs = []
        for seed in range(472, 477):
            directory = folder / f"seed-{seed}"
            if not (directory / "summary.json").is_file():
                continue
            result = json.loads((directory / "summary.json").read_text(encoding="utf-8"))
            meta = json.loads((directory / "model_meta.json").read_text(encoding="utf-8"))
            checkpoint = meta["trainingOptions"]["checkpointSelection"]
            runs.append(dict(seed=seed, epoch=checkpoint.get("epoch"), epochs=meta["epochsRun"],
                             **{k: result[k] for k in ("validationAuroc", "auroc", "missed", "rejected", "review")},
                             good=result["good"], defect=result["defects"],
                             valGood=result["policy"]["counts"]["good"], valDefect=result["policy"]["counts"]["defects"]))
        aggregate = {}
        if runs:
            for key in ("validationAuroc", "auroc", "missed", "rejected", "review"):
                values = [r[key] for r in runs]
                aggregate[key] = dict(mean=mean(values), minimum=min(values), maximum=max(values))
        print(json.dumps(dict(category=category, runs=runs, aggregate=aggregate)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    summarize(parser.parse_args().root)
