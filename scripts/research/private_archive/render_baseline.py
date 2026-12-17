"""Render a Korean Markdown report from aggregates only."""
import argparse
import json
from pathlib import Path


def score(metric):
    return f"{100 * metric['macro_recall']:.2f} ± {100 * metric['fold_sd']:.2f}"


def percentage(value):
    return f"{100 * value:.2f}"


def table(headers, rows):
    yield "| " + " | ".join(str(item).replace("|", "\\|") for item in headers) + " |"
    yield "| " + " | ".join("---" for _ in headers) + " |"
    for row in rows:
        yield "| " + " | ".join(str(item).replace("|", "\\|") for item in row) + " |"
    yield ""


def distribution(summary):
    if summary is None:
        return "—"
    return " / ".join(f"{summary[key]:,.2f}" for key in ("p10", "median", "p90"))


def report(data, frame):
    features = data["features"]
    entries = sorted(((key, method, values["part"][method])
                      for key, values in features.items() for method in ("linear", "knn")),
                     key=lambda row: -row[2]["macro_recall"])
    best, method, metric = entries[0]
    best_input, representation = best.split("/")
    best_settings = data["extraction"][best_input]["settings"]
    input_kind = "원본 크기 타일" if best_settings["mode"] == "tiles" else "전체 사진"
    shuffled = features[best]["part"]["shuffled_linear"]
    serial = features[best]["serial"][method]
    curves = features[best]["part"]["curves"]
    valid_budgets = sorted(int(budget) for budget, value in curves.items() if value is not None)
    yield "# private-d 동결 백본 현상 분류 기준선"
    yield ""
    yield (f"2026년 private-d 사진 {data['analyzed_rows']:,}장에서 부품 유형을 분리해 검증한 결과, "
           f"측정한 조합 중 **{best_settings['model']} · {input_kind} {best_settings['edge']} px "
           f"· {representation} · {method}**의 균형 정확도가 "
           f"**{score(metric)}%**로 가장 높았습니다. 같은 특징의 학습 라벨을 섞은 선형 프로브는 "
           f"{score(shuffled)}%, 같은 조합에 시리얼 기준 분할을 적용하면 {score(serial)}%였습니다. "
           f"5개 폴드 차이는 표준편차로 표시했습니다.")
    yield ""
    expected = {f"{model}-{mode}" for model in (
        "resnet18", "resnet50", "wide_resnet50_2", "convnext_tiny",
        "dinov2_vits14_reg", "dinov2_vitb14_reg",
    ) for mode in ("224", "large", "tiles")}
    missing = sorted(expected - data["extraction"].keys())
    if missing:
        yield "미측정 후보는 " + ", ".join(missing) + "입니다. 추천은 측정한 조건에 한정합니다."
        yield ""
    if valid_budgets:
        low, high = valid_budgets[0], valid_budgets[-1]
        a, b = curves[str(low)][method], curves[str(high)][method]
        gap = 100 * (b["macro_recall"] - a["macro_recall"])
        remaining = 100 * (metric["macro_recall"] - b["macro_recall"])
        yield (f"이 조합을 후속 적응 실험의 성능 기준으로 삼을 수 있습니다. 클래스당 {low}장에서 "
               f"{high}장으로 늘릴 때 평균 균형 정확도는 {score(a)}%에서 {score(b)}%로 "
               f"변했습니다. 차이는 {gap:+.2f}%p이며, {high}장 조건에서 전체 학습 라벨까지 "
               f"늘리면 {remaining:+.2f}%p가 더 변했습니다. 백본 적응의 추가 효과는 같은 "
               "분할의 후속 비교로 확인해야 합니다.")
        yield ""
    low_cost = next((entry for entry in entries if entry[0].split("/")[0].endswith("-224")), None)
    if low_cost and low_cost[0] != best:
        low_key, _, low_metric = low_cost
        fastest = data["extraction"][low_key.split("/")[0]]
        winner = data["extraction"][best_input]
        gpu_factor = (winner["gpu"]["forward_pipeline_ms_per_photo"] /
                      fastest["gpu"]["forward_pipeline_ms_per_photo"])
        delta = 100 * (metric["macro_recall"] - low_metric["macro_recall"])
        yield (f"224 px 기준 후보는 {low_key}로 {score(low_metric)}%였습니다. 최고 조합의 "
               f"균형 정확도는 이보다 {delta:.2f}%p 높았고 GPU 추출에는 "
               f"사진당 {gpu_factor:.2f}배의 시간이 들었습니다.")
        yield ""
    held_out = data["part_only"]["part"]
    seen = data["part_only"]["serial"]
    yield (f"부품 유형 정보만 사용하면 부품 분할에서는 {score(held_out)}%, 시리얼 분할에서는 "
           f"{score(seen)}%였습니다. 시리얼 분할에서 평가 사진의 "
           f"{percentage(seen['seen_part_fraction'])}%는 학습에 등장한 부품 유형에 속했습니다. "
           "새 부품에 적용할 백본은 부품 유형 기준 점수로 비교합니다.")
    yield ""
    yield "## 입력 방식별 최고 균형 정확도"
    yield ""
    yield ("부품 검증에서 입력 방식마다 풀링과 분류기를 비교했습니다. "
           "전체 사진에서 512는 CNN, 518은 DINOv2에 사용했습니다.")
    yield ""
    models = sorted({item['settings']['model'] for item in data["extraction"].values()})
    mode_best = {}
    for key, classifier, values in entries:
        model_mode, representation = key.split("/")
        mode_best.setdefault(model_mode, f"{score(values)} · {representation} · {classifier}")
    yield from table(["백본", "224 (%)", "512/518 (%)", "원본 크기 타일 (%)"], [
        (model, *(mode_best.get(f"{model}-{mode}", "—") for mode in ("224", "large", "tiles")))
        for model in models
    ])
    yield "## 평가 범위"
    yield ""
    yield (f"목록 {data['manifest_rows']:,}장 중 현상 미지정 {data['unknown_rows']:,}장, "
           f"비교 조건 중 하나 이상에서 유효한 특징을 얻지 못한 라벨 사진 "
           f"{data['decode_excluded']:,}장을 제외했습니다. 일반화 기준은 부품 유형 "
           f"{data['partitions']['part']['groups']:,}개를 사용한 5겹 교차검증입니다. "
           f"시리얼 묶음 {data['partitions']['serial']['groups']:,}개를 사용한 5겹 교차검증으로 "
           "같은 부품 유형을 학습에서 본 조건의 영향을 확인했습니다.")
    yield ""
    if all(label == f"C{i + 1}" for i, label in enumerate(data["labels"])):
        yield "클래스 표기는 서버에서 정렬한 중립 라벨에 대응하는 순번입니다."
        yield ""
    yield from table(["현상", "전체", "부품 폴드 학습 최소", "부품 폴드 검증 범위"], [
        (label, sum(fold[i] for fold in data["partitions"]["part"]["test_support"]),
         min(fold[i] for fold in data["partitions"]["part"]["train_support"]),
         f"{min(fold[i] for fold in data['partitions']['part']['test_support'])}–"
         f"{max(fold[i] for fold in data['partitions']['part']['test_support'])}")
        for i, label in enumerate(data["labels"])
    ])
    yield ("분류기는 클래스별 총 가중치를 균등하게 둔 L2 로지스틱 회귀와 코사인 거리 "
           f"{data['settings']['knn_k']}-최근접 이웃 다수결을 사용했습니다. 각 사진의 특징을 L2 정규화했습니다. "
           "모든 백본 가중치는 동결했고, 각 폴드에서는 학습 사진의 특징과 라벨로 분류기만 구성했습니다. "
           "모든 검증 폴드에 전체 클래스가 존재하므로 거시 재현율과 균형 정확도는 동일합니다. "
           "전체 조합 중 최고값을 고른 결과에는 선택 편향이 있을 수 있습니다.")
    yield ""
    yield "## 부품 유형을 분리한 성능과 시리얼 비교"
    yield ""
    yield from table(["백본·입력·풀링", "분류기", "거시 재현율 · 균형 정확도 (%)",
                      "부품 폴드 범위 (%)", "시리얼 균형 정확도 (%)", *data["labels"]], [
        (key, classifier, score(values),
         f"{percentage(values['fold_min'])}–{percentage(values['fold_max'])}",
         score(features[key]["serial"][classifier]),
         *(f"{percentage(mean)} ± {percentage(sd)}" for mean, sd in
           zip(values["per_class_recall"], values["per_class_fold_sd"])))
        for key, classifier, values in entries
    ])
    yield "## 소량 라벨"
    yield ""
    yield (f"각 부품 폴드의 학습 영역에서 클래스마다 원하는 장수를 비복원 추출했습니다. "
           f"조건당 {data['settings']['resamples']}번 다시 추출하고, 한 번 뽑은 사진 순서를 "
           "장수 간에 공유했습니다. 평균과 표준편차는 폴드별 재추출 평균으로 계산했습니다. "
           "어느 폴드에서든 한 클래스가 요구 장수보다 적으면 해당 조건을 생략했습니다.")
    yield ""
    budgets = data["settings"]["budgets"]
    yield from table(["백본·입력·풀링", "분류기", *(f"{n}장/클래스 (%)" for n in budgets)], [
        (key, classifier, *(score(features[key]["part"]["curves"][str(n)][classifier])
                            if features[key]["part"]["curves"][str(n)] is not None else "—"
                            for n in budgets))
        for key, classifier, _ in entries
    ])
    if "common_class_curves" in features[best]["part"]:
        common = ", ".join(data["labels"][index] for index in data["common_curve_labels"])
        yield (f"보조 곡선은 모든 학습 폴드에서 최대 장수까지 확보되는 현상({common})을 "
               "고정해 다시 분류한 결과입니다. 검증 사진도 같은 현상으로 제한했습니다.")
        yield ""
        yield from table(["백본·입력·풀링", "분류기", *(f"{n}장/클래스 (%)" for n in budgets)], [
            (key, classifier, *(score(features[key]["part"]["common_class_curves"][str(n)][classifier])
                                for n in budgets))
            for key, classifier, _ in entries
        ])
    yield "## 대조군"
    yield ""
    yield from table(["분할", "부품 키만 사용 (%)", "학습에서 본 부품의 사진 비율 (%)"], [
        (split, score(details), percentage(details["seen_part_fraction"]))
        for split, details in data["part_only"].items()
    ])
    yield ("부품 키 대조군은 학습에서 본 부품 유형별 다수 클래스를 예측했습니다. 새 부품 유형의 경우 "
           "전체 학습 다수 클래스를 적용했습니다. 라벨 섞기는 각 폴드 학습 라벨에만 적용했습니다.")
    yield ""
    yield from table(["백본·입력·풀링", "라벨을 섞은 선형 프로브 (%)"], [
        (key, score(values["part"]["shuffled_linear"])) for key, values in sorted(features.items())
    ])
    failures = sum(value["linear_nonconvergence"] for protocols in features.values()
                   for value in protocols.values())
    yield f"로지스틱 회귀 반복 한도 도달 건수는 {failures:,}건입니다."
    yield ""
    yield "## 이미지와 추출 비용"
    yield ""
    sample = next(iter(data["extraction"].values()))["gpu"]
    yield from table(["항목", "10백분위 / 중앙값 / 90백분위"], [
        (name, distribution(sample[key])) for name, key in
        [("너비 (px)", "width"), ("높이 (px)", "height"), ("가로/세로", "width_over_height")]
    ])
    if frame:
        yield (f"프레임 점유 검사 {frame['sample']:,}장 중 {frame['measured']:,}장에서 값이 나왔습니다. "
               f"프레임 면적 대비 비율의 10백분위 / 중앙값 / 90백분위는 "
               f"{distribution(frame['frame_fraction'])}입니다.")
        if frame["method"] == "unvalidated_foreground_proxy":
            yield ("프레임 가장자리를 배경으로 시작한 GrabCut의 전경 비율입니다. 사진 속 부품을 직접 "
                   "확인한 점유율은 확보하지 못했습니다. 프레임 경계에 닿는 부품, 지그, 그림자와 "
                   f"배경이 수치에 영향을 줄 수 있습니다. 빈 전경은 {frame['zero_fraction_count']}건이었으며, "
                   f"배경 여백을 2%에서 8%로 바꿀 때 절대 변화량은 "
                   f"{distribution(frame['absolute_change_with_border'])}였습니다.")
        yield ""
    yield ("전체 사진은 224 또는 512/518 정사각형으로 비율을 조정했습니다. 타일 입력은 "
           "512/518 원본 픽셀 크기로 가장자리까지 포함합니다. 요청한 겹침률은 하한이며, "
           "사진 범위에 균등 배치했습니다. 대상보다 작은 축은 패딩합니다. CNN 전역 특징은 "
           "분류 헤드 직전의 풀링 벡터이고, 국소 특징은 세 번째 단계의 특징 맵입니다. "
           "DINOv2는 최종 CLS 및 등록 토큰을 제외한 패치 토큰을 사용했습니다. "
           "타일마다 구한 벡터는 사진 단위로 평균 또는 최댓값을 적용했습니다.")
    yield ""
    yield ("추출 시간은 디코딩된 입력의 전송·정규화·인코딩·특징 읽기를 포함합니다. "
           "사진 디코딩과 리사이즈 대기, 모델 로딩 및 캐시 기록은 제외했습니다. "
           "GPU는 전체 사진에서 배치 처리했고 CPU는 설정별 고정 표본을 사진 단위로 처리했습니다.")
    devices = ", ".join(sorted({item["gpu_model"] for item in data["extraction"].values()}))
    precision = ", ".join(sorted({item["settings"]["precision"] for item in data["extraction"].values()}))
    yield f"측정 GPU는 {devices}이며, GPU 연산 설정은 {precision}, CPU 연산 설정은 FP32입니다."
    settings = next(iter(data["extraction"].values()))["settings"]
    yield (f"사진 배치는 {settings['photo_batch']}장, 한 번에 인코딩하는 입력은 최대 "
           f"{settings['tensor_batch']}개였으며 CPU 연산에는 {settings['threads']}개 스레드를 사용했습니다. "
           f"타일의 요청 겹침률은 {100 * settings['tile_overlap']:g}%였습니다.")
    yield ""
    yield from table(["백본·입력", "입력 길이", "GPU 사진", "GPU ms/장", "CPU 사진", "CPU ms/장",
                      "타일 수 10백분위 / 중앙값 / 90백분위"], [
        (key, item["settings"]["edge"], item["gpu"]["photos"],
         f"{item['gpu']['forward_pipeline_ms_per_photo']:.2f}", item["cpu"]["photos"],
         f"{item['cpu']['forward_pipeline_ms_per_photo']:.2f}", distribution(item["gpu"]["tiles"]))
        for key, item in sorted(data["extraction"].items())
    ])
    yield "## 가중치 출처"
    yield ""
    provenance = {item["settings"]["model"]: item["settings"]["weights"]
                  for item in data["extraction"].values()}
    yield from table(["백본", "배포처", "SHA-256"], [
        (name, f"[공식 가중치]({entry['url']})", f"`{entry['sha256']}`")
        for name, entry in sorted(provenance.items())
    ])
    yield ("DINOv2 등록 토큰 체크포인트는 Apache-2.0, 원저자의 ConvNeXt 배포본은 MIT입니다. "
           "[DINOv2](https://github.com/facebookresearch/dinov2), "
           "[ConvNeXt](https://github.com/facebookresearch/ConvNeXt)")
    yield ""
    yield ("현상 라벨은 날짜가 일치하는 검사 기록의 연결 결과입니다. 해당 현상이 선택한 사진에서 "
           "보이는지 독립 판독으로 검증하지 않았습니다. 분류기가 배경과 촬영 구도에 의존할 수 "
           "있으며, 이 점수만으로 결함 위치 탐지나 생산 배포 성능을 판단할 수 없습니다.")
    yield ""
    yield "## 재현"
    yield ""
    yield ("개발 서버에서 GPU 한 장만 보이도록 설정한 뒤 `extract_features.py`에 `--manifest`, "
           "`--images`, `--weights`, `--cache` 및 공식 DINOv2 소스의 `--dinov2-source`를 "
           "전달합니다. `evaluate_features.py`에는 동일한 목록과 특징 캐시, 그리고 사진 경로별 "
           "부품·시리얼 키가 포함된 `--groups`를 전달합니다. 연구용 가중치와 사진별 특징은 개발 "
           "서버에 보관합니다.")
    yield ""
    yield ("`profile_frames.py`는 프레임 전경의 표본 집계를 생성합니다. 검토한 부품 상자 목록이 "
           "있을 경우 `--boxes`로 전달할 수 있습니다. `render_baseline.py`는 평가와 프레임 점검의 "
           "집계 JSON을 이 형식의 Markdown으로 변환합니다.")


def merge_results(paths):
    combined = json.loads(paths[0].read_text(encoding="utf-8"))
    for path in paths[1:]:
        other = json.loads(path.read_text(encoding="utf-8"))
        partitions = {"features", "extraction", "settings"}
        cohort = {key: value for key, value in combined.items() if key not in partitions}
        if not {"cohort_sha256", "groups_sha256"} <= cohort.keys():
            raise ValueError("Aggregate merge requires verified cohort and group fingerprints")
        if cohort != {key: value for key, value in other.items() if key not in partitions}:
            raise ValueError("Aggregate inputs do not share one cohort and grouped evaluation")
        settings = {key: value for key, value in combined["settings"].items() if key != "knn_device"}
        if settings != {key: value for key, value in other["settings"].items() if key != "knn_device"}:
            raise ValueError("Aggregate inputs use different evaluation settings")
        for key in ("features", "extraction"):
            if combined[key].keys() & other[key].keys():
                raise ValueError("An evaluated condition occurs in multiple aggregate inputs")
            combined[key].update(other[key])
    return combined


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, nargs="+", required=True)
    for name in ("output", "frame"):
        parser.add_argument(f"--{name}", type=Path, required=name != "frame")
    args = parser.parse_args()
    results = merge_results(args.results)
    frame = json.loads(args.frame.read_text(encoding="utf-8")) if args.frame else None
    args.output.write_text("\n".join(report(results, frame)) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
