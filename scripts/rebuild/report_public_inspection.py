"""Create category tables directly from complete server-side aggregate outputs."""

import argparse
import json
from pathlib import Path

from scripts.rebuild.visa_selection import winners


CATEGORIES = ("candle", "capsules", "cashew", "chewinggum", "fryum", "macaroni1",
              "macaroni2", "pcb1", "pcb2", "pcb3", "pcb4", "pipe_fryum")
SUPERVISED = ("fast", "precise", "segnext_t", "segnext_s", "patch_resnet18", "patch_resnet34")
ANOMALY = ("patchcore18", "patchcore34", "padim", "fastflow", "reverse_distillation", "stfpm", "dinomaly")


def table(columns, rows):
    return ["| " + " | ".join(columns) + " |", "|" + "---|" * len(columns),
            *["| " + " | ".join(str(c) for c in row) + " |" for row in rows], ""]


def load(root, category, model):
    family = "visa-ad" if model in ANOMALY else "visa-cls" if model in ("fast", "precise") else "visa-dense"
    return json.loads((root / family / category / model / "summary.json").read_text(encoding="utf-8"))


def numbers(row):
    return f"{row['missed']} / {row['rejected']} / {row['review']}"


def render(root, partial=False):
    out = ["# VisA 품목별 독립 시험", "",
           "양품과 불량은 사진 수다. 미검은 자동 합격한 불량, 과검은 자동 불합격한 양품, 재검은 사람이 볼 사진 수다. "
           "개입은 과검과 전체 재검의 합이다. AUROC와 F1-max는 0~1 범위다. "
           "F1-max는 시험 점수로 계산한 비교 지표다.", ""]
    def available(category, model):
        try:
            load(root, category, model)
        except FileNotFoundError:
            if not partial:
                raise
            return False
        return True

    if partial:
        out.extend(["중간 집계다. 완료한 독립 시험만 실었다. 비어 있는 행과 품목은 아직 측정 중이다.", ""])
    choices = []
    for category in CATEGORIES:
        out.extend([f"## {category}", "", "### 불량 이름표 또는 마스크를 사용한 학습", ""])
        lines = []
        for model in SUPERVISED:
            if not available(category, model):
                continue
            r = load(root, category, model)
            lines.append((model, f"{r['good']} / {r['defects']}", numbers(r), r["rejected"] + r["review"],
                          f"{r.get('auroc',r.get('imageAUROC')):.4f}",
                          f"{r['pixelAUROC']:.4f}" if "pixelAUROC" in r else "해당 없음",
                          f"{r.get('f1Max',r.get('imageF1Max')):.4f}"))
        out += table(["모델", "양품 / 불량", "미검 / 과검 / 재검", "개입", "이미지 AUROC", "픽셀 AUROC", "이미지 F1-max"], lines)
        out.extend(["### 양품 학습", ""])
        lines = []
        for model in ANOMALY:
            if not available(category, model):
                continue
            r = load(root, category, model)
            g, c = r["onlyGood"], r["calibrated"]
            lines.append((model, f"{g['good']} / {g['defects']}", numbers(g),
                          f"{c['good']} / {c['defects']}", numbers(c), f"{r['imageAUROC']:.4f}",
                          f"{r['pixelAUROC']:.4f}", f"{r['imageF1Max']:.4f}"))
        out += table(["모델", "1cls 양품 / 불량", "양품만 보정 시 미검 / 과검 / 재검",
                      "교차 시험 양품 / 불량", "불량 보정 시 미검 / 과검 / 재검", "이미지 AUROC", "픽셀 AUROC", "이미지 F1-max"], lines)
        for group, models in [("분류", SUPERVISED[:2]), ("분할", SUPERVISED[2:4]), ("패치", SUPERVISED[4:]), ("이상 탐지·불량 보정", ANOMALY), ("이상 탐지·양품 보정", ANOMALY)]:
            if not all(available(category, model) for model in models):
                continue
            candidates = []
            for model in models:
                r = load(root, category, model)
                stats = r["policy"]["counts"] if "policy" in r else r["validation"]
                if group == "이상 탐지·양품 보정":
                    stats = r["validationOnlyGood"]
                candidates.append(dict(preset=model, policy=dict(counts=stats)))
            selected = winners(candidates)
            choices.append((category, group, ", ".join(selected["interventions"]),
                            ", ".join(selected["existing"])))
    out += ["## 검증에서 고른 설정", "", "동률은 모두 표시했다. 아래 선택에는 시험 점수를 사용하지 않았다.", ""]
    out += table(["품목", "검사 방식", "미검 → 개입 합계", "기존 미검 → 재검 → 과검"], choices)
    out += ["## 이상 탐지 12개 품목 평균", "",
            "품목을 같은 비중으로 평균했다. 논문과의 차이는 이미지 AUROC 차이이며, "
            "Dinomaly는 논문의 다품목 통합 학습과 제품의 품목별 학습이 달라 직접 차이를 계산하지 않았다.", ""]
    literature = dict(patchcore18=.951, patchcore34=.951, padim=.891, fastflow=.822,
                      reverse_distillation=.960, stfpm=.833)
    lines = []
    for model in ANOMALY:
        if not all(available(cat, model) for cat in CATEGORIES):
            continue
        rows = [load(root, cat, model) for cat in CATEGORIES]
        image, pixel, f1 = [sum(r[key] for r in rows) / len(rows)
                            for key in ("imageAUROC", "pixelAUROC", "imageF1Max")]
        published = literature.get(model)
        lines.append((model, f"{image:.4f}", f"{pixel:.4f}", f"{f1:.4f}",
                      f"{published:.3f}" if published else "통합 0.987",
                      f"{image-published:+.4f}" if published else "별도 조건"))
    out += table(["모델", "이미지 AUROC", "픽셀 AUROC", "이미지 F1-max", "공개 이미지 AUROC", "차이"], lines)
    out += ["## 양품만 등록한 프로젝트의 예상 작업량", "",
            "같은 촬영 유형 안에서 공식 1cls 시험 건수를 합산했다. 과검률의 분모는 양품, "
            "재검률과 개입률의 분모는 전체 사진이다. 촬영 유형별 결함 비율이 달라지면 전체 재검률도 달라진다. "
            "검증할 불량 사진이 없는 상태에서 모든 모델은 기준 미달 사진을 재검으로 보낸다.", ""]
    groups = {"여러 부품": ("candle", "capsules", "macaroni1", "macaroni2"),
              "단일 부품": ("cashew", "chewinggum", "fryum", "pipe_fryum"),
              "PCB": ("pcb1", "pcb2", "pcb3", "pcb4")}
    lines = []
    for name, categories in groups.items():
        for model in ANOMALY:
            if not all(available(cat, model) for cat in categories):
                continue
            stats = [load(root, cat, model)["onlyGood"] for cat in categories]
            good, defect, rejected, reviews = [sum(r[key] for r in stats)
                                              for key in ("good", "defects", "rejected", "review")]
            n = good + defect
            lines.append((name, model, f"{good} / {defect}", f"{100*rejected/good:.1f}%",
                          f"{100*reviews/n:.1f}%", f"{100*(rejected+reviews)/n:.1f}%"))
    out += table(["촬영 유형", "모델", "양품 / 불량", "양품 과검률", "전체 재검률", "전체 개입률"], lines)
    out += ["## 세라믹 독립 시험", "",
            "기존 시험과 같은 보정 집합의 최저 불량 점수로 원점수 미검과 양품 표시 수를 계산했다. "
            "운영 판정에는 보정 불량의 절반을 독립 확인에 남겨 두고, 이 자료로 기준과 자동 합격 허용 여부를 고정했다. "
            "별도 위치 사진과 과거 미검 사진의 겹침은 기존 시험과 같은 원점수 기준이다. "
            "시드에 따라 같은 사진이 반복되므로 시드 사이의 건수를 합산할 수 없다.", ""]
    for dataset, seeds in [("private-a", [41, 42, 43]), ("private-c", [42])]:
        lines = []
        for model in ANOMALY[2:]:
            for seed in seeds:
                path = root / "private-anomaly" / dataset / model / str(seed) / "summary.json"
                if partial and not path.exists():
                    continue
                r = json.loads(path.read_text(encoding="utf-8"))
                if "gateThreshold" not in r:
                    raise ValueError("Requires locked pre-test gate: " + str(path))
                raw, locked = r["beforeGate"], r["afterGate"]
                location = r.get("locations", {}).get("labelme", {})
                past = r.get("locations", {}).get("issue-cases", {})
                def overlap(stats):
                    return f"{stats.get('overlaps', 0)} / {stats['regions']}" if stats else "해당 없음"
                lines.append((model, seed, f"{locked['good']} / {locked['defects']}",
                              f"{raw['missedDefects']} / {raw['flaggedGood']}", numbers(locked),
                              f"{r['imageAUROC']:.4f}", f"{r['pixelAUROC']:.4f}", f"{r['imageF1Max']:.4f}",
                              overlap(location), overlap(past)))
        out += [f"### {dataset}", ""]
        out += table(["모델", "시드", "양품 / 불량", "원점수 미검 / 양품 표시", "운영 미검 / 과검 / 재검",
                      "이미지 AUROC", "픽셀 AUROC", "이미지 F1-max", "위치 겹침 / 결함", "과거 사례 겹침 / 결함"], lines)
    return "\n".join(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--partial", action="store_true")
    args = parser.parse_args()
    args.output.write_text(render(args.root, args.partial), encoding="utf-8")
