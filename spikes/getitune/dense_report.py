"""Render validation counts from a server-exported aggregate file."""

import argparse
from collections import defaultdict
import json
from pathlib import Path


def fraction(hits, total):
    return f"{hits}/{total}" if total else "미측정"


def render(rows):
    groups = defaultdict(dict)
    for row in rows:
        key = (row["task"], row["source"], row["size"], row["variant"])
        scores = row.get("photoScores", {})
        groups[key][row["seed"]] = row
        for method in ("anomaly", "fusion"):
            if method in scores:
                groups[(*key[:3], method)][row["seed"]] = {**row, **scores[method]}
    lines = [
        "# 등록 검증의 설정별 사진 판정",
        "",
        "시드 칸은 불량 재검/불량, 합격 후보 양품/양품, 위치 적중/불량, 재검 문턱 순이다. "
        "이상 점수 단독에는 위치가 없다. 결합은 같은 공간 모델의 위치를 유지한다. "
        "마지막 칸은 3개 시드 중 최저가 불량 재검 95%, 양품 절감 30%, 위치 적중 70%에 "
        "각각 도달했는지를 나타낸다. 미측정은 분모가 없거나 시드가 아직 부족한 경우다.",
        "",
        "| 과제 | 자료 | 사진 | 설정 | 시드 41 | 시드 42 | 시드 43 | 재검 · 절감 · 위치 |",
        "|---|---|---:|---|---|---|---|---|",
    ]
    for (task, source, size, variant), seeds in sorted(groups.items()):
        cells = []
        for seed in (41, 42, 43):
            if seed not in seeds:
                cells.append("미측정")
                continue
            row = seeds[seed]
            location = fraction(row["located"], row["defects"]) if variant != "anomaly" else "해당 없음"
            cutoff = row["threshold"]
            cells.append(" · ".join([
                fraction(row["sent"], row["defects"]), fraction(row["goodSaved"], row["good"]),
                location, f"{cutoff:.6g}" if cutoff is not None else "미측정",
            ]))
        targets = []
        for numerator, denominator, target in (
            ("sent", "defects", .95), ("goodSaved", "good", .30), ("located", "defects", .70)
        ):
            rates = [r[numerator] / r[denominator] for r in seeds.values() if r[denominator]]
            if numerator == "located" and variant == "anomaly":
                targets.append("해당 없음")
            elif len(rates) != 3:
                targets.append("미측정")
            else:
                targets.append("달성" if min(rates) >= target else "미달")
        source = {"private-a": "비공개 데이터 A", "private-b": "비공개 데이터 B",
                  "visa": "VisA", "pitting": "공개 피팅"}[source]
        name = {"detection": "검출", "segmentation": "분할"}[task]
        lines.append("| " + " | ".join([name, source, str(size), variant, *cells, " · ".join(targets)]) + " |")
    return "\n".join(lines) + "\n"


def reserved(decisions, aliases):
    lines = [
        "# 고정 설정의 독립 시험",
        "",
        "문턱은 각 시드의 학습 파생 검증에서 고정했다. 정답 위치와 물체 수는 기본 표시 기준에서 셌다.",
        "",
        "| 과제 | 규모 | 설정 | 자료 | 시드 | 문턱 | 재검 불량 | 합격 후보 양품 | 위치 적중 사진 | 찾은 정답 | 오검 |",
        "|---|---:|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    worst = [
        "", "## 과제·규모별 최저 독립 성능", "",
        "각 분수는 해당 지표의 최저 자료·시드 중 하나다. 양품이 없는 셀은 양품 절감 계산에서 제외했다.", "",
        "| 과제 | 규모 | 고정 설정 | 불량 재검 | 양품 합격 후보 | 위치 적중 사진 |",
        "|---|---:|---|---:|---:|---:|",
    ]
    for decision in decisions:
        measurements = []
        task = {"detection": "검출", "segmentation": "분할"}[decision["task"]]
        for cell in decision["cells"]:
            source = aliases[cell["source"]]
            row = json.loads((Path(cell["root"]) / "frozen-spatial-test.json").read_text())
            if row["threshold"] != cell["threshold"] or row["good"] + row["defects"] == 0:
                raise ValueError("Incomplete independent evaluation")
            measurements.append(row)
            cells = [task, str(decision["size"]), decision["winner"], source, str(cell["seed"]),
                     f"{row['threshold']:.6g}", fraction(row["sent"], row["defects"]),
                     fraction(row["goodSaved"], row["good"]), fraction(row["located"], row["defects"]),
                     fraction(row["found"], row["found"] + row["missed"]), str(row["false"])]
            lines.append("| " + " | ".join(cells) + " |")
        minima = []
        for hit, total in (("sent", "defects"), ("goodSaved", "good"), ("located", "defects")):
            eligible = [row for row in measurements if row[total]]
            if eligible:
                row = min(eligible, key=lambda r: r[hit] / r[total])
                minima.append(fraction(row[hit], row[total]))
            else:
                minima.append("미측정")
        worst.append("| " + " | ".join([task, str(decision["size"]), decision["winner"], *minima]) + " |")
    return "\n".join(lines + worst) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("aggregates", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--reserved", action="store_true")
    parser.add_argument("--private-a-source")
    parser.add_argument("--private-b-source")
    args = parser.parse_args()
    rows = json.loads(args.aggregates.read_text())
    if args.reserved:
        aliases = {args.private_a_source: "비공개 데이터 A", args.private_b_source: "비공개 데이터 B",
                   "visa": "VisA", "pitting": "공개 피팅"}
        args.output.write_text(reserved(rows, aliases))
    else:
        args.output.write_text(render(rows))
