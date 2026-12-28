# 평가 수치 정직성 독립 검토 보고서 — 판정: 조건부 불신 (출시 전 핵심 5건 시정 필요)
순차 현장 확인 게이트(목표 미검률 5% 기준 독립 불량 97묶음 무미검 개방)와 원본 해시 고정 매니페스트 등 운영 안전장치는 견고하게 설계되어 있으나, 저장 평가·검출 평가·첫날 기준 맞춤·재학습 분할·분류 EXIF 전처리에서 구매자에게 실제보다 낙관적인 숫자를 보여 주거나 평가 때와 다른 입력으로 현장을 판정하는 결함 10건(치명 1건, 높음 4건, 중간 4건, 낮음 1건)을 확인했습니다.
특히 ① 분류 모델의 학습·평가 대 현장 검사 EXIF 방향 회전 불일치(치명), ② 위치 검출의 독립 시험 분할 미사용 및 검증 세트 과적합 수치 보고(높음), ③ 저장 평가 자동 합격 요건의 검증 세트 선택 편향(높음), ④ 기본 빠른 재학습의 분할 고정 우회 및 덮어쓰기(높음), ⑤ 화소 동일 재인코딩 사본 및 근접 촬영본의 분할 간 누수(높음)는 구매자가 라인 가동 후 불량 유출이나 대량 과검출로 처음 발견할 위험이 있습니다.

> 검토 범위: 분할·학습·평가·문턱 선택·첫날 기준 맞춤·모델 비교·운영 모델 지정·보고서 경로와 관련 테스트 스위트에 대한 **정적 코드 검토**입니다. 제품 코드는 변경하지 않았습니다. 검토 시점 기준 커밋은 `b7b1ccc33`이며, 공유 개발 서버와 비공개 데이터 A·B·C는 사용하지 않았습니다.

---

## 1. 중요도순 주요 발견 사항 (총 10건: 치명 1 · 높음 4 · 중간 4 · 낮음 1)

### 발견 1. [치명 · 항목 5·1] 분류 모델의 학습·평가와 현장 검사가 EXIF 방향 회전을 다르게 적용함

- **구매자가 오해하게 되는 지점과 현장 위험**
  - 세로·역방향 장착 카메라나 휴대 기기에서 저장된 EXIF `Orientation != 1` JPEG/TIFF/WebP 사진으로 분류 모델(`빠른 분류` 등)을 학습하면, 결과 화면의 정확도와 `놓친 불량` 수는 EXIF 회전이 적용되지 않은 원시 화소 버퍼 방향으로 학습·채점한 값입니다.
  - 반면 단일 사진 판정·폴더 검사·실시간 검사·라인 API·독립 실행 모델 패키지는 모두 `ImageOps.exif_transpose`로 사진을 정방향 회전해 추론하므로, 현장에서 90°/180°/270° 돌아간 입력이 모델에 들어갑니다.
  - 또한 나중에 `가림(mask)` 처리가 포함된 `검사 영역`을 활성화하면 그때만 `_masked_file`이 `exif_transpose`를 적용하므로, 학습 당시와 방향이 뒤바뀝니다. 화소 중복 해시(`pixelSha256`)도 `exif_transpose` 없이 계산되어 EXIF 태그만 다른 동일 사진을 중복으로 걸러 내지 못합니다.
  - 대조적으로 검출·분할·이상 영역·원본 패치 모델은 학습·평가 단계에서도 EXIF 회전을 적용합니다.
- **근거 코드 및 줄 번호**
  - 가림(`mask`) 없는 분류 학습 사진은 원본을 그대로 하드링크(`os.link`): `backend/api/v2/model_manifests.py:138`, `backend/api/v2/inspection_region.py:632-637` (반면 `_masked_file`은 `ImageOps.exif_transpose` 호출: `backend/api/v2/inspection_region.py:619-624`).
  - 분류 학습·평가에서 `exif_transpose` 미호출: `backend/engine/frozen_features.py:50-51` (`Image.open(path)` → `convert("RGB").resize(...)`), `backend/engine/getitune_runtime.py:68-69, 96-97` → `backend/engine/getitune_portable.py:73-76`.
  - 현장 판정·단일 판정·독립 실행 패키지·미리보기는 `ImageOps.exif_transpose` 호출: `backend/api/v2/routes.py:1351, 3054, 3090`, `backend/api/v2/package_example.py:124` (설명 열지도 `exif_transpose` 적용 여부는 `backend/tests/test_crosscheck_explain_2026_12_20.py:158-175`에서 확인).
  - 정합성이 맞는 다른 유형: `backend/api/v2/detection.py:236-245`, `backend/api/v2/segmentation.py:358-359`, `backend/engine/patchcore_tiles.py:16-17`, `backend/engine/dense_patch.py:16-18`.
  - `pixelSha256` 해시 계산에서 `exif_transpose` 미호출: `backend/api/v2/duplicate_labels.py:38-41`.

### 발견 2. [높음 · 항목 2·4] 불량 위치 검출은 3분할을 설정해도 독립 `시험` 세트를 평가하지 않고, 선택·조기 종료·문턱에 모두 쓴 `검증` 수치를 보고하며 저장 평가 요건에도 인정함

- **구매자가 오해하게 되는 지점과 현장 위험**
  - 기본 검출 분할은 `학습(75%) / 검증(25%)`만 만듭니다. 매뉴얼(`docs/manual/quality.md:447`) 안내대로 첫 학습 전 `학습·검증·시험 비율 정하기`(예: 70/15/15)를 지정해 `splitCounts.test > 0`과 `annotations_test.json`이 생성되더라도, 일반 검출 어댑터(축 정렬·회전 박스)와 평가기는 `test`를 읽지 않고 `val`만 평가합니다.
  - 그 동일한 `val` 세트는 최고 회차 체크포인트 선택(`val/mar_100` 또는 회전 박스의 `mAP50-95`), 학습률 감소·조기 종료, 기본 불합격 확신도 문턱(`best_confidence_threshold`, 상한 `0.6`)을 모두 맞춘 사진입니다.
  - 화면에 `검증` 표지가 붙어 있기는 하나, `designation.stored_pass_facts`가 이 `val` 결과(불량 30장 이상 · 놓친 불량 0장 · 위치를 찾지 못한 불량 사진 0장)를 그대로 자동 합격의 저장 평가 요건(`저장 평가 기준 충족`)으로 인정합니다.
- **근거 코드 및 줄 번호**
  - 기본 2분할 및 3분할 스냅샷: `backend/api/v2/detection.py:150-188, 227-245`, `backend/api/v2/routes.py:2183`.
  - `test` 분할 무시(원본 패치 모델 `patch`가 아닐 때): `backend/engine/getitune_adapter.py:87-89` (`splits = ["train", "val"]`), `backend/engine/rfdetr_fit.py:24-29, 83-84`, `backend/engine/getitune_detection.py:112-114` (`if split != "val": continue`).
  - 동일 `val`에서 체크포인트·조기 종료·문턱 결정: `backend/engine/getitune_fit.py:342-351, 358, 388`, `backend/api/v2/verdict.py:11, 66-70`.
  - `val` 결과를 저장 평가 기준 충족 근거로 채택: `backend/api/v2/designation.py:904-957, 1000`.

### 발견 3. [높음 · 항목 2] 저장 평가 자동 합격 판정이 무미검 시 `검증`과 `시험` 중 불량 장수가 더 많은 쪽을 택해, 이상 영역의 구조적 무미검 `검증` 세트가 독립 `시험`을 대체함

- **구매자가 오해하게 되는 지점과 현장 위험**
  - 이상 영역 모델의 `calibrate`는 `검증` 불량 점수의 최솟값(`min(scores)`)을 기준으로 삼고 `pass_cut = min(good_cut, threshold)`로 설정하므로, 점수가 유한한 `검증` 불량은 정의상 `놓친 불량 = 0장`입니다.
  - 기본 층화 분할(`anomaly.stratified_splits`)은 불량 부품 묶음 `N`개를 `검증 = (N + 1) // 2`, `시험 = N // 2`로 배정합니다. 따라서 불량 묶음이 홀수(예: `N = 59` → 검증 30장, 시험 29장)이거나 사용자 비율에서 검증이 시험보다 클 때, 독립 `시험` 불량이 30장 미만이고 양쪽 모두 무미검이면 `stored_pass_facts`가 불량 수가 많은 `검증 30장 · 미검 0장`을 선택합니다.
  - 이 규칙 자체는 매뉴얼(`docs/manual/auto-pass.md:41`)에 기술되어 있으나, 이상 영역의 구조적 무미검 특성과 결합하면 독립 `시험`이 30장에 미달해도 운영 현황·지정 확인 창·서명용 보고서 첫 쪽에 저장 평가 기준 충족으로 표시됩니다. 현장 불량 97묶음 순차 검증이 별도로 남아 있어 즉시 자동 합격이 열리지는 않지만, 두 필수 관문 중 하나가 자기 적합 수치로 통과됩니다.
- **근거 코드 및 줄 번호**
  - 홀수 불량 묶음의 `val` 우세 분할: `backend/api/v2/anomaly.py:43-57` (`splits = ["val"] * ((n + 1) // 2) + ["test"] * (n // 2)`).
  - `val` 불량 점수 최솟값으로 문턱 결정(`놓친 불량 = 0` 구조적 보장): `backend/api/v2/anomaly.py:82-95, 211-218`.
  - 무미검 시 `max(comparable, key=lambda item: (has_misses(item), item["defects"]))` 선택: `backend/api/v2/designation.py:930-955`.
  - 서명용 보고서 저장 평가 줄 표시: `backend/api/v2/report_cover.py:888-893`, `docs/manual/auto-pass.md:7, 41`.

### 발견 4. [높음 · 항목 3] 기본 분할 프로젝트에서 사진 변경 후 재학습할 때 `frozenTrainingSplits`를 참조하지 않아 `학습 ↔ 시험` 이동이 발생하고, 기본 빠른 재학습은 고정 기록마저 덮어씀

- **구매자가 오해하게 되는 지점과 현장 위험**
  - 첫 학습 전에 수동 비율(`customSplit`)을 설정하지 않은 기본 프로젝트에서는 네 작업의 기본 분할기(`store.assign_splits`, `photo_pages.append`, `anomaly.partitions`, `detection.assign_splits`)가 모두 `frozenTrainingSplits`를 읽지 않습니다.
  - ① 이상 영역·검출·분할은 사진이 1장만 추가·삭제되어도 전체 묶음의 순열 또는 정렬이 달라져 이전 `학습` 사진이 `시험/검증`으로, 이전 `시험` 사진이 `학습`으로 이동할 수 있습니다.
  - ② 분류는 이름표를 비우거나(`label: null`) 두 사람 확인에서 반려(`label_quality.reject`)되면 `store.move_photo(..., None)`이 `photo["split"] = None`으로 초기화합니다. 다시 이름표를 붙이면 부족한 비율 칸으로 배정되므로 이전 `학습` 사진이 `시험`에(또는 반대로) 들어갈 수 있습니다.
  - ③ 이 상태에서 기본 빠른 재학습(`candidateBudget=1`, `advanced=None`)을 실행하면 `training_options.configure`의 분할 변경 검사(`if advanced is not None:`)를 건너뛰고 학습이 완료되며, `meta["frozenTrainingSplits"].update(splits)`가 이전 고정 기록을 덮어씁니다(반대로 고급 학습이나 `보통`/`꼼꼼하게` 후보 탐색은 `configure`가 422 오류로 차단합니다).
  - ④ 분류에서 30장 미만(75/25/0)으로 시작했다가 이후 새 불량 묶음을 추가해 30장을 넘기면 기존 사진은 `train`/`val`에 남고 새로 들어온 사진이 집중적으로 `test`(15% 목표)에 몰려, 시험 세트가 특정 후속 촬영분으로 편향됩니다.
- **근거 코드 및 줄 번호**
  - `advanced is not None`일 때만 `configure` 검사 호출 및 `frozenTrainingSplits` 덮어쓰기: `backend/api/v2/routes.py:2003-2016, 2059-2082, 2148, 2203`, `backend/api/v2/training_options.py:1339-1348`.
  - 기본 분류 분할·증분 가져오기(`frozenTrainingSplits` 미참조, 30장 기준 비율 전환): `backend/api/v2/store.py:368-369, 379-417`, `backend/api/v2/photo_pages.py:348-386`.
  - 두 사람 확인 반려 시 `split` 초기화: `backend/api/v2/label_quality.py:441-450`.
  - 이상 영역·검출·분할의 전체 재할당: `backend/api/v2/anomaly.py:31-57`, `backend/api/v2/detection.py:150-188`.
  - 수동 비율(`customSplit`) 사용 시에만 `frozenTrainingSplits` 보존: `backend/api/v2/training_options.py:1128-1185`.

### 발견 5. [높음 · 항목 1] 동일 이름표의 화소 동일 재인코딩 사본(`pixelSha256`)과 `groupKey` 없는 연속 프레임·다중 촬영 부품이 `학습`과 `검증/시험`으로 갈라짐

- **구매자가 오해하게 되는 지점과 현장 위험**
  - `duplicate_labels.py`가 디코딩된 화소 해시(`pixelSha256`)를 계산하지만, 학습 시작 차단(`require_none`)은 분류·이상 영역에서 *서로 다른* 이름표가 붙은 경우(`len(labels) > 1`)만 거절합니다. 같은 이름표가 붙은 재저장본·형식 변환본(예: PNG와 BMP/WebP)은 파일 바이트 `sha256`이 달라 학습이 그대로 허용되며, 모든 분할기와 중복 사진 필터는 바이트 `sha256`만 보므로 한 장은 `학습`, 사본은 `시험`으로 들어가 시험 성적을 부풀립니다.
  - 또한 현장 근거(`field_evidence.py`)에는 64비트 시각 지문(dHash, 해밍 거리 ≤ 4)으로 비슷한 사진을 묶는 기능이 있으나 학습·검증·시험 분할에는 시각 유사도 검사가 전혀 없습니다. 연속 프레임이나 같은 부품을 두 번 찍은 사진은 작업자가 `groupKey`를 수동 지정하지 않으면 분할 양쪽에 흩어집니다.
  - 기본 분류 분할(`store.assign_splits`, `photo_pages.append`)은 수동으로 지정한 `groupKey`조차 무시합니다. 부수적으로 `routes.py:1440-1447`은 `groupKey`만 단독 수정할 때 분류·검출·분할을 허용하는 반면, `routes.py:1452-1453`은 이름표와 함께 보낼 때 `부품 키는 정상 참조 검사에서 지정할 수 있습니다.` 오류를 돌려주어 동작이 일관되지 않습니다.
- **근거 코드 및 줄 번호**
  - `pixelSha256`은 모순 이름표(`len(labels) > 1`) 차단에 한정: `backend/api/v2/duplicate_labels.py:38-102`.
  - 바이트 `sha256`만 사용하는 분할기 및 중복 필터: `backend/api/v2/store.py:397-413`, `backend/api/v2/photo_pages.py:258-259, 365-382, 415`, `backend/api/v2/anomaly.py:20-24` (`detection.py:157-160`, `training_options.py:1130-1155` 공용), `backend/api/v2/ocr_learning.py:114, 232`.
  - 현장 근거에만 존재하는 dHash 시각 묶기: `backend/api/v2/field_evidence.py:393-397, 450-476`.
  - `groupKey` 수정 가드 불일치: `backend/api/v2/routes.py:120, 1440-1453`.

### 발견 6. [중간 · 항목 2·4] `첫날 기준 맞춤` 화면이 문턱을 맞춘 동일 현장 사진에서 `맞춘 기준` 성능과 이항 95% 신뢰 범위를 제시함

- **구매자가 오해하게 되는 지점과 현장 위험**
  - `fit_pass`는 확인 사진 중 합격 후보가 된 불량의 최고 점수 바로 위(`round(maximum + 0.0001, 4)`)로 판정 기준을 올려, 확신도 100% 불량이 없는 한 동일 표본의 `합격 후보가 되는 불량`을 구조적으로 `0장`으로 만듭니다.
  - `fit_reject`도 불합격 후보 중 양품 비율이 `5%` 이하인 최저 문턱을 탐색한 뒤, `proposal`이 곧바로 같은 `rows`에서 `after` 지표와 이항 95% 신뢰 구간(`interval95`)을 계산합니다.
  - 화면 하단 주석(`web/src/messages.calibration.ts:133-134`)은 불합격 후보 양품 비율의 동일 표본 적합 한계만 알립니다. 합격 후보 불량 `0장`의 자기 적합성과, 데이터에 의존해 문턱을 고른 뒤 같은 표본으로 계산해 통계적 피복률이 깨진 `사람이 확인하는 비율 (95% 범위 …)`에 대한 경고는 없습니다.
- **근거 코드 및 줄 번호**
  - `interval95`, `fit_reject`, `fit_pass`, `after = outcome(proposed)`: `backend/api/v2/calibration.py:70, 282-311, 722-726`.
  - 화면 표 및 주석: `web/src/screens/operation/CalibrationPanel.tsx:419-495`, `web/src/messages.calibration.ts:133-143`.

### 발견 7. [중간 · 항목 4] 소규모 `시험` 분할 및 불균형 분류에서 큰 숫자 `정확도(%)`가 불확실성 구간 없이 `100%` 등으로 표시됨

- **구매자가 오해하게 되는 지점과 현장 위험**
  - 분류 프로젝트가 30장을 막 넘어 `시험` 사진이 5장 안팎(예: 양품 3장·불량 2장)인 경우에도 `usedForSelection=False`라는 이유만으로 결과 화면 `ScoreBlock`이 신뢰 구간 없이 큰 숫자 `100% 정확도`를 표시합니다(`total < 20`일 때 하단 조언 문장에 변동 가능성 한 줄만 붙습니다).
  - 양품 95장·불량 5장에서 불량 5장을 전부 양품으로 잘못 판정해도 `ScoreBlock`은 `95% 정확도`를 크게 표시하며, `metrics` 배열에도 불량 재현율·정밀도 없이 전체 `정확도`만 들어갑니다(상단 판단 요약의 `무엇을 놓치는가`가 놓친 불량 장수를 따로 보여 주나 점수 영역 자체는 전체 비율만 강조합니다).
  - 또한 `usedForSelection=True`일 때 `ScoreBlock`의 큰 숫자는 `정답 / 전체`(`score: null`)로 가리면서도, 같은 함수가 만드는 `metrics[0]`에는 여전히 `정확도 XX%`가 들어갑니다.
- **근거 코드 및 줄 번호**
  - `score`, `metrics[0]`, `fewSamples` 처리: `web/src/api/http/mapping.ts:468, 558, 570`.
  - `ScoreBlock` 렌더링: `web/src/components/ScoreBlock.tsx:24-30`.
  - 문구 정의: `web/src/messages.ts:960, 1076, 1094, 1100`.

### 발견 8. [중간 · 항목 5] 문자 읽기(OCR) 미세조정 학습·전후 정확도 평가와 현장 검사의 전처리(`sparse`, `trim_edges`)가 다름

- **구매자가 오해하게 되는 지점과 현장 위험**
  - 기대 문자열(`expected`) 규칙이 있는 문자 영역에서 현장 판독과 기준 보정(`ocr_runtime.py`)은 희소 전경 대비 확장(`sparse=True`)과 정책 버전 3에 따른 앞뒤 공백 제거(`trim_edges=(policy_version == 3)`)를 켜고 추론합니다.
  - 그러나 리더 미세조정 변형 생성과 모델 결과 보고서의 학습 전·후 문자/문자열 정확도 계산(`ocr_train.py`)은 기본값(`sparse=False, trim_edges=True`)으로 `read_crop`과 `enhance`를 호출합니다. 따라서 보고서의 정확도와 실제 현장 판독 조건이 어긋납니다.
- **근거 코드 및 줄 번호**
  - 학습·평가 측 기본값 호출: `backend/engine/ocr_train.py:31-46, 87-92` (`runtime.read_crop(crop, session, alphabet, enhanced)`, `runtime.enhance(crop, mode)`).
  - 현장 추론 측 조건부 옵션: `backend/engine/ocr_runtime.py:120-159, 193-199, 256-257` (`sparse=policy_version == 3 and rule.get("expected") is not None, trim_edges=policy_version == 3`).
  - 보고서 표지 KPI: `backend/api/v2/report_cover.py:1094-1127`.

### 발견 9. [중간 · 항목 3·4] 이름표 정정 뒤 `다시 평가`를 실행해도 기본 결과 화면은 학습 당시 숫자를 유지하면서, 저장 평가 자동 합격 자격은 무조건 차단함

- **구매자가 오해하게 되는 지점과 현장 위험**
  - 시험 사진의 잘못된 이름표를 고치고 `다시 평가(_reevaluate)`에서 `놓친 불량 0장`을 확인해도, `GET /models/{id}/results`는 학습 당시 매니페스트 기준의 `frozenResults`를 계속 주 결과로 반환합니다(`stale` 경고만 추가).
  - 반대로 `designation.stored_pass_facts`는 `entry.get("evaluations")` 목록이 비어 있지 않기만 하면 재평가 성적과 무관하게 즉시 `None`을 반환합니다. 따라서 재평가에서 35/35 무미검을 확인하더라도 새 모델을 다시 학습하기 전에는 저장 평가 기준 충족으로 표시되지 않습니다.
- **근거 코드 및 줄 번호**
  - 기본 결과 경로가 `frozenResults` 우선 반환: `backend/api/v2/routes.py:2705-2715, 2867`.
  - 재평가 경로: `backend/api/v2/routes.py:3625-3695`.
  - `entry.get("evaluations")` 존재 시 무조건 `None` 반환: `backend/api/v2/designation.py:913-917`, `backend/api/v2/report_cover.py:890-892`.

### 발견 10. [낮음 · 항목 2] 미세조정 분류 모델은 `검증` 세트의 `(놓친 불량, 과검출)` 최소화로 회차를 고르므로 소규모 프로젝트에서 검증 수치 낙관 편향이 생김

- **구매자가 오해하게 되는 지점과 현장 위험**
  - 기본 `빠른 분류(frozen_resnet18)`가 `학습` 내부 3겹 교차검증만으로 온도와 `passGate.cutoff`를 정하는 것과 달리, GetiTune 미세조정 분류 경로(`efficientnet_b0`, `efficientnet_v2_s`)는 매 회차 `검증` 세트에서 `(misses, rejects)`가 최소인 `recall_checkpoint`를 고릅니다.
  - 30장 미만이라 `시험` 세트가 없는 프로젝트에서는 그 동일 `검증` 세트의 `놓친 불량` 장수가 결과 화면과 보고서에 핵심 수치로 표시됩니다. 다만 이 경로는 `passGate.cutoff=None`으로 두어 자동 합격을 열지 않으며, `usedForSelection=True` 경고가 함께 표시됩니다.
- **근거 코드 및 줄 번호**
  - `recall_checkpoint` 선택: `backend/engine/getitune_fit.py:246, 278-291, 358, 380-383`.
  - 30장 미만 `test` 미생성: `backend/api/v2/store.py:381-387`.
  - 보고서 경고: `backend/api/v2/report_cover.py:814, 946`.

---

## 2. 여섯 가지 검토 항목별 상세 분석

### 2.1 항목 1 — 분할 간 누수 (동일 사진·이름 변경·재인코딩·근접 촬영·증강·타일)

| 누수 경로 | 코드의 방지 장치 | 남아 있는 공백 (근거) |
| --- | --- | --- |
| 완전 동일 사진 (같은 바이트) | `sha256` 기준 중복 그룹화 및 동일 분할 배정 (`store.py:397-413`, `photo_pages.py:365-382`, `anomaly.py:20-24`, `ocr_learning.py:114, 232`) | 없음 (단, 기본 재학습으로 분할을 재계산하면 이전 실행 대비 이동 가능 → 발견 4) |
| 이름만 바꾼 복사본 | 바이트 `sha256` 기준이므로 파일명이 달라도 동일 사진으로 처리 | 없음 (위와 동일) |
| 형식 변환·메타데이터 변경 재인코딩본 | `pixelSha256`으로 분류·이상 영역에서 *서로 다른 이름표* 간 학습 차단 (`duplicate_labels.py:38-102`) | *같은 이름표* 사본은 학습이 허용되며, 분할기와 중복 정리 필터는 바이트 `sha256`만 보므로 분할 양쪽에 갈라짐 (`store.py:397`, `anomaly.py:21`, `photo_pages.py:289` → 발견 5). 또한 `pixel_digest`가 `exif_transpose` 미적용 (`duplicate_labels.py:38-41` → 발견 1) |
| 근접 촬영·연속 프레임·동일 부품 중복 촬영 | 수동 `groupKey`가 있는 경우 이상 영역·검출·분할·수동 3분할(`apply_split`)에서 동일 분할로 묶음 (`anomaly.py:20-24`, `training_options.py:1130-1155`) | 분할 단계에 시각 유사도(dHash 등) 검사 없음 (`field_evidence.py:393-397`은 현장 근거 묶기 전용). 기본 분류 분할은 `groupKey` 자체를 무시 (`store.py:379-417`, `photo_pages.py:339-386`). `groupKey` 수정 API 가드 불일치 (`routes.py:1440-1453`) |
| 증강·합성 불량 복사본 | 합성 불량 도너와 생성 대상 모두 `split == "train"`으로 엄격 제한 (`synthetic_defects.py:124-156`, `segmentation_dataset.py` 학습 분할 전용) | 없음 (정적 검토 기준 양호) |
| 큰 사진의 타일이 양쪽 분할에 혼입 | 원본 사진 단위 분할 완료 후 타일링 수행 및 `check_splits`로 원본 경로·해시 교차 차단 (`inspection_tiles.py:94`) | 없음 (정적 검토 기준 양호) |

### 2.2 항목 2 — 선택을 통한 누수 및 화면별 숫자 출처 추적

| 화면 / 경로 | 보고되는 숫자 | 계산된 사진 분할 | 같은 분할에서 이뤄진 선택 | 비고 / 위험 |
| --- | --- | --- | --- | --- |
| 결과 확인 (`ScoreBlock`, `mapping.ts:558-570`) | 분류 `정확도`, `정답 수` | 30장 이상: `test` / 30장 미만: `val` | `test`: `빠른 분류`에서는 없음, 미세조정에서는 없음(후보 탐색 시 `validation_only` 격리). `val`: 체크포인트(`recall_checkpoint`)·후보 선택 | `val`일 때 `score: null`로 큰 백분율은 숨기나 `metrics[0]`에 `%` 유지 (발견 7, 10) |
| 결과 확인 (`detectionMapping.ts`, `verdict.py`) | 검출 위치 적중 수, `놓친 불량`, `위치를 찾지 못한 불량 사진` | 항상 `val` (3분할 설정 시에도 `test` 미사용) | 체크포인트(`val/mar_100` 또는 `mAP50-95`), 조기 종료, `best_confidence_threshold` | **높음** — 발견 2 |
| 결과 확인 (`anomaly.py`, `anomalyMapping.ts`) | 이상 영역 `놓친 불량`, 과검출, 시험 기준 | `val`(기준 설정) / `test`(독립) 분리 반환 | `val`에서 `min(val_defects)`와 `good_cut` 계산 (`anomaly.py:82-95, 215-218`) | 저장 평가 게이트가 `val`을 선택할 수 있음 (발견 3) |
| 결과 확인 (`PassEvidence`, `field_evidence.py`) | `현장 확인` 불량 묶음, `놓칠 수 있는 비율`(95% 상한) | 학습·검증·시험 해시 및 부품 제외 후 **사후 현장 도착분** | 없음 (고정된 모델·합격선 하나에 대해 도착 순서대로 집계) | 건전함 (3절 참고) |
| 첫날 기준 맞춤 (`CalibrationPanel`, `calibration.py:722-726`) | `맞춘 기준` 전후 비교, `합격 후보가 되는 불량`, `사람이 확인하는 비율` + 95% 범위 | 확정된 현장 사진 묶음 `rows` | 동일 `rows`에서 `fit_reject`와 `fit_pass` 문턱 선택 | **중간** — 선택 후 동일 표본 평가 및 CI (발견 6) |
| 모델 나란히 보기 (`ComparisonView`, `training_options.py`) | `미검`, `과검`, `재검`, 오분류 불량 수 | `test` 우선(없으면 `val`, 검출은 `val`) | 각 모델 학습 시 문턱은 고정되어 있으나, 검출은 `val` 기반 | `differentLabelPhotos`·`photoIdsHash` 불일치 시 순위 금지 확인 |
| 현장 보류 비교 (`field_learning.py:482-516`) | 후보 모델 `놓친 불량`, `과검출`, `재검` | `fieldHoldout` (학습 이전 동결, 학습·가져오기 차단) | 없음 (`created_at > fieldFrozenAt` 요구) | 건전함 |
| 운영 모델 지정 & 현황 (`DesignateDialog`, `designation.py:904-957, 1000`) | `저장 평가` 충족 여부 (`30장 이상 · 미검 0장`), 지정 경고 | `facts`와 `test` 중 무미검이면 불량 장수가 더 큰 쪽 선택 | 검출: `val`에서 문턱·체크포인트 선택 / 이상 영역: `val`에서 `min(defects)` 선택 | **높음** — 발견 2, 3 |
| 서명용 모델 보고서 (`report_cover.py:823-950, 1094-1127`) | `놓친 불량`, `재검률`, `과검출`, `저장 평가`, OCR 전후 정확도 | 위 각 모델의 저장 평가와 동일 | 위와 동일 (재평가 시 `reevaluated` 안내로 대체) | OCR은 `sparse`/`trim_edges` 불일치 (발견 8) |
| 서명용 현장 검사 보고서 (`report_tables.py:760-862`, `report_cover.py`) | `놓친 불량 정정`, `과검출 정정`, `확인 없이 자동 합격` | 실제 검사 사진 (독립 정답 없음) | 없음 (단, 표본 외 미확인 사진의 불량 여부는 미상임을 명시) | 건전함 |

### 2.3 항목 3 — 분할 이후의 변경 (재라벨링·사진 추가·재학습·재평가·두 사람 확인·고정 평가 세트)

- **이미 학습된 모델의 기록 보호 (건전함)**: `model_manifests.preserve`와 `freeze`(`backend/api/v2/model_manifests.py:56, 95`)가 원본 바이트(`sha256`)를 내용 주소 저장소로 고정하고 `manifest.json`을 동결하므로, 이후 사진 삭제·교체·재라벨링이 기존 모델의 `frozenResults`나 `manifest.json`을 변조하지 못합니다.
- **기본 재학습에서의 `학습 ↔ 시험` 이동 (발견 4)**: 기본 분할 프로젝트는 `frozenTrainingSplits`를 읽지 않고 분할을 새로 계산하며, 빠른 재학습(`advanced=None`)은 `training_options.configure` 검증(`routes.py:2148`, `training_options.py:1339-1348`)을 건너뛰고 `frozenTrainingSplits`를 덮어씁니다(`routes.py:2203`).
- **이름표 해제 및 두 사람 확인 반려 (발견 4)**: 분류에서 `label=null`로 옮기거나 두 사람 확인 반려(`label_quality.py:441-450`)가 일어나면 `store.move_photo(..., None)`(`store.py:368-369`)이 `split=None`으로 지워 재라벨링 시 다른 분할로 이동할 수 있습니다.
- **다시 평가(`_reevaluate`, 발견 9)**: `routes.py:3625-3695`는 수정된 현재 이름표로 별도 매니페스트를 남겨 재채점하지만, 기본 결과 화면은 여전히 `frozenResults`를 반환하고 `designation.stored_pass_facts`(`designation.py:916-917`)는 재평가 존재만으로 저장 평가 요건을 영구 `None` 처리합니다.
- **고정 현장 보류 세트(`fieldHoldout`, 건전함)**: `routes.py:1048, 2104`와 `field_learning.py:254, 343-392, 514-516`이 학습·가져오기 중복을 막고 `created_at > fieldFrozenAt`인 모델만 비교합니다.

### 2.4 항목 4 — 숫자의 이름 대 실제 계산식·분모·소규모 시험 세트 불확실성

- **`정확도` (`ScoreBlock`, `mapping.ts:558-570`, `messages.ts:960, 1094`)**: 실제 식은 `round(correct / total * 100)`입니다. 전체 사진이 분모이므로 양품 비중이 높은 불균형 자료에서 불량을 전부 놓쳐도 높은 백분율이 나오며, `5 / 5` 같은 소규모 `시험` 세트에서도 신뢰 구간 없이 `100%`를 크게 표시합니다(20장 미만 조언 문장만 존재: `mapping.ts:468`, `messages.ts:1076`). `usedForSelection=True`일 때도 `metrics[0]`에는 백분율이 남습니다.
- **`놓친 불량` (`designation.py`, `report_cover.py`, `docs/manual/glossary.md`)**: 자동 합격 **보류 전** 모델 판정이 합격 후보(`OK`)가 된 불량 사진 수입니다. 분모는 평가 분할의 불량 사진 수입니다. 검출·분할의 `위치를 찾지 못한 불량 사진`은 별도 지표로 유지되어 두 수를 혼동하지 않도록 분리되어 있습니다(양호).
- **`과검출` (`report_cover.py`, `messages.ts`)**: 양품 사진 중 모델이 불합격(`NG`)으로 판정한 수입니다(단, 이상 영역 모델 보고서에서는 `시험 기준 이상인 양품`과 `운영 불합격 판정`을 함께 표기).
- **`재검률` (`report_cover.py`, `docs/manual/reports.md`)**: 모델 보고서는 표본 확인 전 재검 비율, 현장 검사 보고서는 처리 사진 중 실제 재검 비율(표본 포함)로 분모·범위를 매뉴얼과 표지에 구분합니다.
- **`사람이 얼마나 확인하는가` / `놓칠 수 있는 비율` / `첫날 기준 맞춤` 95% 범위**: `PassEvidence`와 `sequential_gate.py:8-22`의 단측 95% 순차 신뢰 상한은 보수적입니다. 반면 `CalibrationPanel`의 95% 범위(`calibration.py:70`)는 문턱 선택 직후 동일 표본에 적용되어 피복률이 낮아집니다(발견 6).
- **`검증` 대 `시험` 용어**: 분류 화면과 `ComparisonView`는 `검증`(모델 선택 사용)과 `시험`(분리)을 배지와 문구로 구별합니다. 다만 검출은 사용자가 3분할을 지정해도 `val`만 평가하므로 결과는 `검증`으로 남고 저장 평가 게이트에서도 `검증`이 통과 근거로 쓰입니다(발견 2, 3).

### 2.5 항목 5 — 평가 대 실제 검사 전처리·마스크·리사이즈·타일·가속 정합성

| 검사 유형 | EXIF 회전 (학습·평가 vs 현장) | 가림·검사 영역 | 리사이즈·타일·정규화 | 화질 개선 / 가속 |
| --- | --- | --- | --- | --- |
| 분류 (`빠른 분류`, GetiTune) | **불일치 (치명, 발견 1)**: 무가림 학습·평가는 미적용, 현장·단일 판정·패키지·가림 학습은 `exif_transpose` 적용 | 가림 활성 시 PNG 저장(`inspection_region.py:619-624`) | 동일(`RGB`, `BILINEAR`, 정규화 상수 일치: `frozen_features.py:51`, `getitune_portable.py:74-80`) | 학습형 복원은 강제 `REVIEW`(`routes.py:3021-3022`) |
| 불량 위치 검출 (축 정렬·회전) | 일치: 스냅샷 단계에서 `exif_transpose` 후 PNG 저장(`detection.py:236-245`) | `training_source`에서 동일 마스크 적용 | 동일(`rgb_letterbox_top_left`, 타일 병합 `merge_tiles` 공용) | 패키지 가속 동등성 게이트 `TOLERANCE=0.001`(`package_example.py:31, 326`) |
| 불량 영역 분할 | 일치: 스냅샷 단계에서 `exif_transpose` 후 PNG 저장(`segmentation.py:358-359`) | 동일 | 동일(`segmentation_geometry.run_mask` 공용) | 동일 |
| 이상 영역 (PatchCore 등) | 일치: `patchcore_tiles.py:16-17`에서 학습·평가·추론 공용 | 동일 | 동일(`tiles`, `score_map` 공용) | 동일 |
| 원본 패치 모델 | 일치: `dense_patch.py:16-18` 공용 | 동일 | 동일 | 동일 |
| 문자 읽기 (OCR) | 별도 크롭 기준 | 지정 영역 크롭 | **불일치 (중간, 발견 8)**: 평가·학습은 `sparse=False, trim_edges=True`, 현장 추론은 `policy_version==3` 및 `expected` 조건부 적용(`ocr_train.py:35, 91` vs `ocr_runtime.py:256-257`) | 해당 없음 |

### 2.6 항목 6 — 테스트 검증 현황과 미검증 공백

- **실패 시 결함을 잡아 주는 기존 테스트가 있는 속성**
  - 원본 고정·재라벨링·삭제 후 매니페스트 불변성 및 재평가 분리: `backend/tests/test_v2_model_manifests.py`
  - 타일 경계 분할 누수 차단(`check_splits`) 및 학습 분할 전용 합성: `backend/tests/test_inspection_tiles.py`
  - 복원 모델 학습·평가 분할 겹침 차단 및 보정 후 미검 증가 거절: `backend/tests/test_v2_enhancement.py`
  - 순차 현장 확인 97묶음, `BUNDLE_PHOTO_CAP=5` 재집계 일관성, 예외 영구 제거: `backend/tests/test_field_evidence.py`, `backend/tests/test_review_realdata_fixes_2026_12_18.py`, `backend/tests/test_crosscheck_mutation_2026_12_17.py`
  - `fieldHoldout` 고정·변조 차단·`revision_conflict`: `backend/tests/test_v2_field_learning.py`
  - `첫날 기준 맞춤`의 판정 기준 단방향 상승, 불합격 표본 중지, 두 사람 확인 대기 제외: `backend/tests/test_day_one_calibration.py`
  - `놓친 불량` 대 `위치를 찾지 못한 불량 사진` 분리 및 보고서 문구 일치: `backend/tests/test_missed_count_surfaces.py`
  - 저장 평가 최소 30장 하한 및 완화 확인 문구: `backend/tests/test_operations_criterion.py`
  - 검출 기본 확신도 상한 `0.6` 및 후보 탐색 시 박스 한도 처리: `backend/tests/test_detection_operating_threshold.py`, `backend/tests/test_v2_training_options.py`
  - 가속·패키지 래스터/확률 동등성: `backend/tests/test_flow_package_raster_parity.py`
- **깨져도 실패하는 테스트가 없는 공백**
  - **발견 1**: 분류 학습(`frozen_features.py`, `getitune_runtime.py`)과 현장 검사(`routes.py:3054`, `package_example.py:124`) 간 EXIF 회전 정합성 테스트 없음 (`test_v2_explanations.py`는 설명 열지도만 확인).
  - **발견 2**: v2 검출 3분할에서 `annotations_test.json`을 실제로 채점하는지 확인하는 테스트 없음. 참고로 `backend/tests/test_evaluation_split_selection.py`는 레거시 v1 `routes_evaluation._paired_evaluation_paths`만 시험하며 v2 `getitune_adapter.py` / `Detector.evaluate`를 시험하지 않습니다.
  - **발견 3**: 이상 영역 홀수 불량 묶음에서 `stored_pass_facts`가 `test`(29장) 대신 `val`(30장)을 채택하지 못하게 막는 테스트 없음.
  - **발견 4**: 기본(비고급) 재학습에서 사진 1장 추가·삭제 또는 분류 이름표 해제·반려 후 `frozenTrainingSplits`가 보존되는지 확인하는 테스트 없음(`test_v2_training_options.py:355`는 수동 `apply_split` 경로만 시험).
  - **발견 5**: 동일 이름표 `pixelSha256` 재인코딩 사본이 분할 양쪽에 갈라지지 않는지 확인하는 테스트 없음(`test_review_realdata_fixes_2026_12_18.py:540`은 *모순 이름표*만 시험).
  - **발견 7**: 소규모 `시험` 세트(`5 / 5`)에서 `ScoreBlock`에 불확실성 안내/구간이 표시되는지, `usedForSelection=True`일 때 `metrics[0]`에 `%`가 숨겨지는지 검증하는 테스트 없음.
  - **발견 8**: `ocr_train.evaluate`와 `ocr_runtime.predict` 간 `sparse`/`trim_edges` 동등성 테스트 없음.

---

## 3. 점검 결과 건전하게 구현된 부분

1. **내용 주소 기반 원본 보관 및 모델별 동결 매니페스트**: `backend/api/v2/model_manifests.py:56-148`은 원본을 `sha256`으로 검증·보관하고 `manifest.json`을 동결하여 이후 데이터 변경이 기존 모델 평가 근거를 덮어쓰지 못하게 합니다.
2. **분할 후 타일링 및 학습 분할 전용 합성**: 타일 생성 전 원본 단위 분할을 검증(`backend/engine/inspection_tiles.py:94`)하고, 합성 불량 도너와 생성 대상을 `split == "train"`으로만 제한합니다(`backend/engine/synthetic_defects.py:124-156`).
3. **`빠른 분류` 학습 내부 3겹 교차검증 문턱 설정**: `backend/engine/frozen_classifier_fit.py:66-102`와 `backend/engine/pass_cutoff.py:7-36`은 `train` 내부 3겹 교차검증으로만 온도와 `passGate.cutoff`를 고르며, `validation_only` 학습에서는 `validation-groups.json`을 비워 후보 선택용 `val`이 출시 근거로 재사용되는 것을 막습니다(`backend/api/v2/routes.py:2665-2669`).
4. **후보 탐색의 `시험` 분할 격리**: `backend/api/v2/search_jobs.py:295-315`는 다중 후보 비교 시 `validation_only=True`로 `test`를 숨긴 채 `val`로 순위를 매깁니다(`backend/engine/getitune_fit.py:131`).
5. **화질 개선(복원) 누수 차단 및 학습형 보정 강제 재검**: `backend/api/v2/enhancement.py:468-476`은 복원 모델의 `train` 사진(`sha256` 또는 `groupKey`)이 검사 모델의 `val`/`test`에 겹치면 차단하고, 학습형 복원 보정은 항상 `REVIEW`로 보류합니다(`backend/api/v2/routes.py:3021-3022`).
6. **순차 현장 확인 게이트 및 예외 제거**: `backend/api/v2/sequential_gate.py:4-22`와 `backend/api/v2/field_evidence.py:24, 393-476, 1015-1065`는 목표 미검률 5%에서 무미검 독립 불량 97묶음을 요구하며, 학습·이전 현장 근거 해시/부품 제외, dHash 기반 `BUNDLE_PHOTO_CAP = 5` 묶음 연결, 도착 순서 접두어 집계, 두 사람 확인 동의 강제, 담당자 조기 허용 예외 영구 제거를 일관되게 적용합니다.
7. **동결 현장 보류 세트(`fieldHoldout`)**: `backend/api/v2/field_learning.py:254, 343-392, 514-516`과 `backend/api/v2/routes.py:1048, 2104`가 중복 유입을 막고 `created_at > fieldFrozenAt` 조건을 검증합니다.
8. **독립 실행 패키지의 자동 합격 보류 및 가속 동등성 게이트**: `backend/api/v2/packages.py:219-243`은 독립 실행 패키지를 항상 `suspendOK=True`로 내보내고, `backend/api/v2/package_example.py:31, 326-339`는 가속 백엔드와 CPU ONNX 간 점수 차(`0.001`) 및 관대한 판정 이동을 검증합니다.

---

## 4. 정적 검토에서 실행하지 않은 항목 및 공개 데이터 확인 스크립트

- **실행하지 않은 항목**
  - 본 검토는 정적 코드 분석만 수행했으며, 개발 서버의 테스트 스위트(`pytest`, 브라우저 테스트), GPU 학습, 비공개 데이터 A·B·C 점검은 실행하지 않았습니다(실행 테스트 0건).
  - Chromium 외 브라우저(Edge, Firefox, Safari)의 보고서 인쇄/PDF 쪽 나눔(`docs/manual/reports.md:100`)과 HTTP 유입 이전의 카메라/PLC 프레임 획득 계층은 검토 범위 밖입니다.
- **의문을 확정할 수 있는 짧은 공개 데이터 검증 스크립트 (기술만 함, 미실행)**
  1. **GetiTune/Datumaro 미세조정 분류의 EXIF 로더 동작 확인(발견 1 보조)**: 합성 비대칭 PNG(상단 흰색·하단 검정)를 만들고 EXIF `Orientation = 6`(90° CW)을 삽입한 JPEG를 저장한 뒤, 격리 엔진 Python 환경(`MODU_GETITUNE_PYTHON`)에서 `getitune_fit.py`가 사용하는 데이터셋 로더의 반환 배열 형상 `(H, W)`와 상·하 화소 값을 `PIL.Image.open` 및 `ImageOps.exif_transpose`와 대조하면 미세조정 학습 자체가 `raw`인지 `upright`인지 즉시 판별됩니다.
  2. **이상 영역 홀수 분할의 저장 평가 낙관 편향 및 `첫날 기준 맞춤` 95% CI 피복률 확인(발견 3·6)**: 공개 MVTec AD 한 범주 또는 합성 정규·이상 점수 분포(`seed` 1,000회 반복)에서 불량 59개를 `val=30 / test=29`로 나누어 `calibrate`의 `min(val_defects)`를 적용했을 때 `val` 미검 0장 대비 실제 `test` 미검 발생 비율을 측정하고, 동일 현장 표본에서 `fit_reject`/`fit_pass` 직후 계산한 `interval95`가 독립 후속 배치의 실제 재검률을 포함하는 빈도(95% 대비 실제 피복률)를 시뮬레이션으로 확인할 수 있습니다.
