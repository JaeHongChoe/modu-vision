"""Re-evaluate the frozen held-out scores in the deployed review-queue order."""
import argparse
import json
from pathlib import Path

from backend.api.v2.classification_gate import policy


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def report(root):
    print("| 시험 대상 | 검증 전체 양/불 | 재검 목록 불량/전체 | 재검 상위 10% 적중/검토 | 상위 25% 적중/검토 | 상위 50% 적중/검토 |")
    print("|---|---:|---:|---:|---:|---:|")
    for name in ["gate-12", "ceramic-gate-5"]:
        for folder in sorted((root/name).glob("*/resnet18")):
            rows=read(folder/"scores.json")["val"]
            facts=policy(rows, {"ok"}, read(folder/"model_meta.json"), read(folder/"validation-groups.json"), {}, "m")
            top=facts["validationReviewRanking"]
            c=facts["counts"]
            selected = [f'{r["defectsFound"]}/{r["reviewed"]}' for r in top[1:]]
            print(f'| {folder.parent.name} | {c["good"]}/{c["defects"]} | {top[0]["totalDefects"]}/{top[0]["total"]} | '
                  + " | ".join(selected)+" |")


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    report(p.parse_args().root)
