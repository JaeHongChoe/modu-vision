"""Choose resolution across categories on high-shot training photos only."""
import argparse
from contextlib import redirect_stdout
import csv
import json
import os
from pathlib import Path
import random
import sys

import numpy as np
from sklearn.metrics import roc_auc_score
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend/engine"))
from patchcore_fit import fit
from patchcore_tiles import score_map
from scripts.rebuild.benchmark_device import gpu_fit


def run(root, output):
    with (root/"split_csv/2cls_highshot.csv").open(encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r["split"] == "train"]
    torch.set_num_threads(2)
    for category in sorted({r["object"] for r in rows}):
        good, bad = [[root/r["image"] for r in rows if r["object"] == category and r["label"] == role]
                     for role in ("normal","anomaly")]
        rng = random.Random(42)
        rng.shuffle(good)
        rng.shuffle(bad)
        train, val = good[:96], good[96:144]+bad[:48]
        for size in (256,384,512):
            torch.manual_seed(42)
            with gpu_fit(), torch.inference_mode(), open(os.devnull,"w",encoding="utf-8") as sink, redirect_stdout(sink):
                model = fit(train,"cuda",size,32,backbone="wide_resnet50_2",mode="whole",
                            samples_per_tile=256,bank_size=1536,candidate_limit=6144)
                def forward(batch):
                    return model(torch.from_numpy(batch).cuda()).cpu().numpy()
                scores = [float(score_map(p,dict(tileSize=size,overlap=32,inputMode="whole"),forward).max()) for p in val]
                del model
                torch.cuda.empty_cache()
            with output.open("a", encoding="utf-8") as f:
                f.write(json.dumps(dict(category=category,size=size,nGood=48,nDefect=48,
                                        auc=roc_auc_score([0]*48+[1]*48,scores)))+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root",type=Path)
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    run(args.root,args.output)
