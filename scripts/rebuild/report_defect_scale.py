"""Stratify an already fixed classifier by mask area for error analysis only."""
import argparse
import csv
import json
from pathlib import Path

import numpy as np
from PIL import Image
from sklearn.metrics import roc_auc_score

from scripts.rebuild.visa_classification import split_rows


def report(visa, runs):
    with (visa/"split_csv/2cls_highshot.csv").open(encoding="utf-8") as f:
        masks = {r["image"]: r["mask"] for r in csv.DictReader(f) if r["split"]=="test" and r["mask"]}
    print("\n### 작은 결함의 분류 순위\n")
    print("공식 시험 마스크에서 표시 면적이 전체 사진의 0.1% 미만이면 작은 결함으로 구분했다. "
          "이 면적은 256×256에서 합계 약 66픽셀이다. 가늘고 긴 결함도 포함되며 선폭과 면적은 다르다. "
          "각 크기 구간 AUROC는 같은 품목의 전체 시험 양품과 해당 불량만으로 계산했다.\n")
    print("| 품목 | 시험 양품 | 작은 불량 수 / AUROC | 그 밖의 불량 수 / AUROC |\n|---|---:|---|---|")
    for path in sorted(runs.glob("*/resnet18/scores.json")):
        category = path.parent.parent.name
        rows = [r for r in split_rows(visa, category) if r[2]=="test"]
        normal = []
        bad = [[],[]]
        for (filename,truth,_),(label,pred,confidence) in zip(rows,json.loads(path.read_text(encoding="utf-8"))["test"],strict=True):
            assert truth==label
            score = confidence if pred=="ng" else 1-confidence
            if truth=="ok":
                normal.append(score)
                continue
            mask = masks[Path(filename).relative_to(visa).as_posix()]
            with Image.open(visa/mask) as im:
                fraction = (np.asarray(im.convert("L"))>0).mean()
            bad[int(fraction>=.001)].append(score)
        def summary(values):
            if not values:
                return "0 / —"
            return f'{len(values)} / {roc_auc_score([0]*len(normal)+[1]*len(values),normal+values):.4f}'
        print(f"| {category} | {len(normal)} | {summary(bad[0])} | {summary(bad[1])} |")


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("visa",type=Path)
    p.add_argument("runs",type=Path)
    args=p.parse_args()
    report(args.visa,args.runs)
