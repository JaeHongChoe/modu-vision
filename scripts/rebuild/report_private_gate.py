"""Evaluate immutable private test scores using only the original validation split for policy."""
import argparse
import json
import os
from pathlib import Path

from backend.api.v2 import anomaly
from scripts.rebuild.visa_metrics import counts


def report(folder):
    files = sorted(folder.glob("*/*/*/score-rows.json"))
    print("| 자료·시드 | 학습 양품 | 보정 양/불 | 독립 심사 불량 | 상한 / 추가 필요 | 시험 양/불 | AUROC | 기존 심사 미/과/재 | 새 심사 미/과/재 | 검증 상위 10% 포착 | 검증 상위 25% 포착 | 시험 상위 25% 포착 |")
    print("|---|---:|---:|---:|---:|---:|---:|---|---|---|---|---|")
    for path in files:
        evidence = json.loads(path.read_text(encoding="utf-8"))
        summary = json.loads(path.with_name("summary.json").read_text(encoding="utf-8"))
        if summary["dataset"] == "private-c":
            from scripts.rebuild.private_anomaly import private_c_groups
            lots = private_c_groups(Path(os.environ["MV_DATA"]) / "datasets/private-c")
            for row in evidence:
                row["partId"] = lots[row["photoId"]]
        val = [r for r in evidence if r["split"]=="val"]
        test = [r for r in evidence if r["split"]=="test"]
        independent = {r["photoId"] for r in [r for r in val if r["label"]=="defect"][1::2]}
        gate_rows = [dict(r, split="test" if r["photoId"] in independent else "val") for r in val]
        data = []
        for strict in (False,True):
            facts = anomaly.assessment(gate_rows, {}, "m", .10, require_release=strict)
            c = counts([(r["label"]=="defect", anomaly.decision(r["score"],facts)) for r in test])
            data.append(f'{c["missed"]}/{c["rejected"]}/{c["review"]}')
        from backend.api.v2.classification_gate import ranked_capture
        def capture(row):
            return f'{row["defectsFound"]}/{row["totalDefects"]} ({row["reviewed"]}/{row["total"]}장)'
        top = facts["validationReviewRanking"]
        held = ranked_capture([(r["score"],r["label"]=="defect") for r in test if anomaly.decision(r["score"], facts) == "REVIEW"])
        bound = "근거 없음" if facts["missRateUpper95"] is None else f'{facts["missRateUpper95"]:.1%}'
        print(f'| {summary["dataset"]} {summary["seed"]} | {summary["train"]} | '
              f'{facts["calibration"]["good"]}/{facts["calibration"]["defects"]} | '
              f'{facts["independentMisses"]}/{facts["independentDefects"]} | {bound} / '
              f'{facts["additionalZeroMissDefectsNeeded"]} | {c["good"]}/{c["defects"]} | {summary["imageAUROC"]:.4f} | '
              f'{data[0]} | {data[1]} | {capture(top[1])} | {capture(top[2])} | {capture(held[2])} |')


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("folder",type=Path)
    report(p.parse_args().folder)
