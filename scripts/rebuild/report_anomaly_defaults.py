"""Compare saved summaries under the two explicitly named VisA protocols."""
import argparse
import json
from pathlib import Path
from statistics import mean

from backend.api.v2 import anomaly
from backend.api.v2.classification_gate import upper95
from scripts.rebuild.visa_metrics import counts

PUBLISHED = dict(candle=.986, capsules=.816, cashew=.973, chewinggum=.991, fryum=.962,
                 macaroni1=.975, macaroni2=.781, pcb1=.985, pcb2=.973, pcb3=.979, pcb4=.996, pipe_fryum=.998)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def actions(d):
    return f'{d["missed"]}/{d["rejected"]}/{d["review"]}'


def report(root, archive):
    methods = ["patchcore_auto", "padim", "reverse_distillation", "stfpm", "fastflow", "dinomaly"]
    averages = []
    gaps = []
    for method in methods:
        print(f"\n#### {method}\n")
        print("| 품목 | 1cls 시험 양/불 | 기존 → 새 AUROC | 256 중간값 / 문헌 | 교차 시험 양/불 | 교차 AUROC | 기존 불량보정 미/과/재 | 새 양품보정 미/과/재 | 새 불량보정 미/과/재 | 양품만 보정 시 교차 양품 재검/전체 (95% 상한) | 보정 양품 재검/전체 | CPU ms/장 | 프로세스 최대 MiB |")
        print("|---|---:|---:|---:|---:|---:|---|---|---|---:|---:|---:|---:|")
        summary = []
        totals = [0,0,0,0]
        for cat in PUBLISHED:
            patch = method == "patchcore_auto"
            folder = root/("final-ad" if patch else "new-ad")/cat/method
            old = read(archive/cat/("patchcore18" if patch else method)/"summary.json")
            data = read(folder/"summary.json")
            scores = read(folder/"score-rows.json")
            held = set(scores["held"])
            cohort = [r for r in scores["records"] if r["photoId"] in held]
            decisions = []
            good_calibration = anomaly.assessment(scores["calibration"], {}, method, .10, require_release=True)["validationOperatingCounts"]
            for extra in [[], scores["evidence"]]:
                policy = anomaly.assessment(scores["calibration"]+extra, {}, method, .10, require_release=True)
                decisions.append(counts([(r["label"]=="defect", anomaly.decision(r["score"],policy)) for r in cohort]))
            full, indep = data["onlyGood"], decisions[0]
            good_reviews = indep["review"] - (indep["defects"] - indep["missed"])
            good_risk = f'{good_reviews}/{indep["good"]} ({upper95(good_reviews,indep["good"]):.1%})'
            comparison = "—"
            if patch:
                intermediate = read(root/"new-ad"/cat/method/"summary.json")
                comparison = f'{intermediate["imageAUROC"]:.3f} / {PUBLISHED[cat]:.3f}'
            auc = (old["imageAUROC"], data["imageAUROC"], data["acceptance"]["imageAUROC"])
            summary.append(auc)
            for i, count in enumerate((full["good"], full["defects"], indep["good"], indep["defects"])):
                totals[i] += count
            if patch and PUBLISHED[cat] - auc[1] > .03:
                gaps.append(f"{cat} ({auc[1]-PUBLISHED[cat]:+.3f})")
            print(f'| {cat} | {full["good"]}/{full["defects"]} | {auc[0]:.3f} → {auc[1]:.3f} | {comparison} | '
                  f'{indep["good"]}/{indep["defects"]} | {auc[2]:.3f} | {actions(old["calibrated"])} | '
                  f'{actions(indep)} | {actions(decisions[1])} | {good_risk} | {good_calibration["reviewed"]}/{good_calibration["good"]} | '
                  f'{data["meanMsPerPhoto"]:.0f} | {data["inferenceProcessPeakMiB"]:.0f} |')
        old, new, intersection = map(mean, zip(*summary))
        print(f"\n12품목 평균은 전체 시험 {old:.4f} → {new:.4f}, 교차 시험 {intersection:.4f}다.")
        averages.append((method,totals,old,new,intersection))
    references = dict(patchcore_auto=.951,padim=.891,reverse_distillation=.960,stfpm=.833,fastflow=.822)
    print("\n### 방법별 평균과 공개 수치의 차이\n")
    print("| 방법 | 전체 12품목 시험 양/불 | 기존 → 새 AUROC | 문헌 / 차이 | 독립 교차 시험 양/불 | 독립 AUROC |")
    print("|---|---:|---|---|---:|---:|")
    for method,totals,old,new,independent in averages:
        ref=references.get(method)
        comparison=f"{ref:.3f} / {new-ref:+.4f}" if ref else "통합 학습 0.987 (조건 다름)"
        print(f"| {method} | {totals[0]}/{totals[1]} | {old:.4f} → {new:.4f} | {comparison} | "
              f"{totals[2]}/{totals[3]} | {independent:.4f} |")
    print("\nPatchCore가 공개 수치보다 0.03 넘게 낮은 품목과 차이는 " + ", ".join(gaps) + "이다.")
    print("\n### PatchCore 사진 1장의 CPU 시간과 메모리\n")
    print("세션 적재 후 각 품목의 첫 학습 양품 한 장을 네 번 처리했다. 첫 처리와 이후 세 번의 중앙값을 표시했다. 추가 RSS는 세션 적재 직후 대비 2ms 간격 최대 증가량이다.\n")
    print("| 품목 | 계측 사진 수 / 반복 횟수 | 입력 원본 크기 | 첫 처리 ms | 이후 중앙값 ms | 세션 적재 MiB | 추가 MiB |")
    print("|---|---:|---|---:|---:|---:|---:|")
    for cat in PUBLISHED:
        profile=read(root/"final-ad"/cat/"patchcore_auto/profile.json")
        print(f'| {cat} | 1 / 4 | {profile["width"]}×{profile["height"]} | {profile["firstMs"]:.0f} | '
              f'{profile["warmMedianMs"]:.0f} | {profile["baselineMiB"]:.0f} | {profile["extraMiB"]:.0f} |')


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("archive", type=Path)
    args = p.parse_args()
    report(args.root, args.archive)
