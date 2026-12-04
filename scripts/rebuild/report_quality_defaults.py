"""Emit aggregate tables only. Stored photo paths and model scores stay on the server."""
import argparse
import json
from pathlib import Path
from statistics import mean

from backend.api.v2 import anomaly, verdict
from scripts.rebuild.visa_metrics import counts, metrics


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def interval(values, digits):
    fmt = lambda x: f"{x:.{digits}f}"
    return f"{fmt(mean(values))} [{fmt(min(values))}–{fmt(max(values))}]"


def classifier(directory):
    result = read(directory / "summary.json")
    scores = read(directory / "scores.json")
    policy = verdict.validation_policy(scores["val"], {"ok"}, None, .10)
    test = verdict.validation_counts(scores["test"], {"ok"}, policy["effectiveThreshold"],
                                    policy["effectiveDefectThreshold"], policy["reviewAllNormal"])
    val = policy["counts"]
    return (f'{val["good"]}/{val["defects"]}', f'{test["good"]}/{test["defects"]}',
            f'{result["auroc"]:.4f}', f'{test["missed"]}/{test["rejected"]}/{test["review"]}',
            f'{val["missed"]}/{val["rejected"]}/{val["review"]}')


def report(root):
    print("### VisA 분류 독립 시험\n")
    print("기존 설정은 학습 시드 472~476의 평균 [최소–최대]다. 건수 순서는 미검/과검/재검이다.\n")
    print("| 품목 | 검증 양/불 | 시험 양/불 | 기존 학습 횟수 | 기존 AUROC | 기존 미검 | 기존 과검 | 기존 재검 | 동결 AUROC | 동결 시험 건수 | 동결 검증 건수 |")
    print("|---|---:|---:|---:|---|---|---|---|---:|---|---|")
    for folder in sorted((root/"frozen").glob("*/resnet18")):
        category = folder.parent.name
        base = [read(p) for p in (root/"spread"/category/"fast").glob("*/summary.json")]
        if not base:
            continue
        val, test, auc, operating, held = classifier(folder)
        old = [interval([r[k] for r in base], d) for k, d in
               (("auroc", 4), ("missed", 1), ("rejected", 1), ("review", 1))]
        print("|", " | ".join([category, val, test, str(len(base)), *old, auc, operating, held]), "|")
    print("\n### 세라믹 분류\n")
    print("| 저장 분할 | 검증 양/불 | 시험 양/불 | 동결 AUROC | 시험 미검/과검/재검 | 검증 미검/과검/재검 |")
    print("|---|---:|---:|---:|---|---|")
    for folder in sorted((root/"ceramic-cls").glob("*/resnet18")):
        print("|", " | ".join((folder.parent.name, *classifier(folder))), "|")
    print("\n### VisA 이상 탐지\n")
    print("| 품목·모델 | 독립 시험 양/불 | 독립 AUROC | 양품만 보정 미검/과검/재검 | 불량 포함 보정 미검/과검/재검 | 1cls 시험 양/불 | 1cls AUROC | CPU 평균 ms/장 | 추론 프로세스 최대 MiB |")
    print("|---|---:|---:|---|---|---:|---:|---:|---:|")
    for path in sorted((root/"new-ad").glob("*/*/summary.json")):
        folder = path.parent
        result = read(path)
        rows = read(folder/"score-rows.json")
        held = set(rows["held"])
        test = [r for r in rows["records"] if r["photoId"] in held]
        policies = [anomaly.assessment(rows["calibration"] + extra, {}, "m", .10)
                    for extra in ([], rows["evidence"])]
        decisions = [counts([(r["label"]=="defect", anomaly.decision(r["score"], p)) for r in test]) for p in policies]
        shares = [f'{d["missed"]}/{d["rejected"]}/{d["review"]}' for d in decisions]
        full = result["onlyGood"]
        print(f'| {folder.parent.name} · {folder.name} | {decisions[0]["good"]}/{decisions[0]["defects"]} | '
              f'{result["acceptance"]["imageAUROC"]:.4f} | {" | ".join(shares)} | '
              f'{full["good"]}/{full["defects"]} | {result["imageAUROC"]:.4f} | '
              f'{result["meanMsPerPhoto"]:.0f} | {result["inferenceProcessPeakMiB"]:.0f} |')


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    report(parser.parse_args().root)
