"""Retrospective, fixed-rule diagnostic on the shared capsules holdout."""
import argparse
import json
from pathlib import Path

import numpy as np
from sklearn.metrics import roc_auc_score

from backend.api.v2 import anomaly, verdict
from scripts.rebuild.visa_classification import split_rows


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def percentile(sample, x):
    return np.searchsorted(np.sort(sample), x, side="right") / len(sample)


def measure(root, visa):
    rows = split_rows(visa, "capsules")
    cls = read(root/"frozen/capsules/resnet18/scores.json")
    ad = read(root/"final-ad/capsules/patchcore_auto/score-rows.json")
    held = set(ad["held"])
    anomaly_scores = {r["photoId"]:r["score"] for r in ad["records"] if r["photoId"] in held}
    cls_good = [conf if pred=="ng" else 1-conf for y,pred,conf in cls["val"] if y=="ok"]
    anomaly_good = [r["score"] for r in ad["calibration"]]
    older = verdict.validation_policy(cls["val"], {"ok"}, None, .10)
    only_good = anomaly.assessment(ad["calibration"], {}, "m", .10)
    test = [r for r in rows if r[2]=="test"]
    y, ranking = [], []
    missed = blocked = 0
    for (path,label,_), (ytrue,pred,conf) in zip(test,cls["test"],strict=True):
        photo = Path(path).relative_to(visa).as_posix()
        if photo not in held:
            continue
        assert ytrue == label
        score = anomaly_scores[photo]
        rank = max(percentile(cls_good, conf if pred=="ng" else 1-conf), percentile(anomaly_good,score))
        y.append(label=="ng")
        ranking.append(rank)
        if label=="ng" and pred=="ok" and conf>=older["effectiveThreshold"]:
            missed += 1
            blocked += anomaly.decision(score, only_good)!="OK"
    print(json.dumps(dict(good=y.count(False),defects=y.count(True),oldMisses=missed,
                          blockedByAnomaly=int(blocked),fusionAuroc=roc_auc_score(y, ranking))))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root",type=Path)
    parser.add_argument("visa",type=Path)
    args=parser.parse_args()
    measure(args.root,args.visa)
