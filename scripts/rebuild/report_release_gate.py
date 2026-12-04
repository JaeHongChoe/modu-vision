"""Report actual qualification and explicitly conditional gate-size scenarios."""
import argparse
import json
from pathlib import Path
from statistics import mean

from backend.api.v2 import classification_gate, verdict


def read(p):
    return json.loads(p.read_text(encoding="utf-8"))


def counts(d):
    return f'{d["missed"]}/{d["rejected"]}/{d["review"]}'


def row(folder):
    d = read(folder/"summary.json")
    p = d["policy"]
    v = p["counts"]
    gate_misses = p["independentMisses"]
    rows = read(folder/"scores.json")
    unlocked = verdict.validation_counts(rows["test"], {"ok"}, p["effectiveThreshold"], p["effectiveDefectThreshold"])
    future = []
    for n in (60,120):
        can_release = p["reason"] != "no_training_pass_cutoff" and classification_gate.upper95(gate_misses, n) <= .05
        future.append(counts(unlocked if can_release else d))
    top = p["validationRanking"]
    return [folder.parent.name, f'{v["good"]}/{v["defects"]}',f'{d["good"]}/{d["defects"]}',
            f'{gate_misses}/{p["independentDefects"]}',f'{100*p["missRateUpper95"]:.1f}%',
            str(p["additionalZeroMissDefectsNeeded"]), counts(d),
            *(f'{t["defectsFound"]}/{t["totalDefects"]} ({t["reviewed"]}/{t["total"]}장)' for t in top[1:3]),
            *future]


def report(root):
    for folder in ("gate-12","gate-30","ceramic-gate-5","ceramic-gate-12"):
        print(f'\n#### {folder}\n')
        print("| 품목 또는 고정 분할 | 검증 양/불 | 시험 양/불 | 기준상 미검/독립 불량 | 상한 | 추가 무미검 불량 | 실제 시험 미검/과검/재검 | 검증 상위 10% 포착 | 상위 25% 포착 | 60개 가정 시 시험 미검/과검/재검 | 120개 가정 시 시험 미검/과검/재검 |")
        print("|---|---:|---:|---:|---:|---:|---:|---|---|---|---|")
        for summary in sorted((root/folder).glob("*/resnet18/summary.json")):
            print("|", " | ".join(row(summary.parent)), "|")
    print("\n#### capsules 백본 비교\n")
    print("| 백본 | 검증 양/불 | 시험 양/불 | 검증 AUROC | 시험 AUROC | 보류 해제 가정 미검/과검/재검 | 기본 미검/과검/재검 |")
    print("|---|---:|---:|---:|---:|---:|---:|")
    folders = [root/"gate-12/capsules/resnet18", *sorted((root/"capsules-alternatives/capsules").iterdir())]
    for f in folders:
        d = read(f/"summary.json")
        p = d["policy"]
        scores = read(f/"scores.json")
        unlocked = verdict.validation_counts(scores["test"], {"ok"}, p["effectiveThreshold"], p["effectiveDefectThreshold"])
        print(f'| {f.name} | 72/12 | 241/40 | {d["validationAuroc"]:.4f} | {d["auroc"]:.4f} | {counts(unlocked)} | {counts(d)} |')


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    report(parser.parse_args().root)
