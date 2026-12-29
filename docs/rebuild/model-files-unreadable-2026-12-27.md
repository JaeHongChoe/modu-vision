# R325 모델 설명 파일이 손상된 경우

기준 `2f3cfc666c6c4bf23dcd1a71454b144fdc9125b4` → 제품·시험 `c5dca13ece9fd07c13a5ffeab5236fe213365fe1`. 모델 행에만 선택 항목 `filesUnreadable`을 보탰다. 해당 행과 결과 화면에 “모델 파일을 읽을 수 없습니다. 이 모델로는 검사할 수 없습니다. 모델을 다시 학습하거나 백업에서 복원하십시오.”를 표시한다. 운영 중인 경우 자동 판정을 중지하고 다른 모델 지정은 허용한다.

## 2차 수정

제품 `a9ae4fcd0`, 시험 `fcf24bf88e6cab88e42b0cda0f0f67ccc2059b99`. 학습이나 후보 시험이 끝나지 않았으면 해당 안내를 먼저 표시한다. 완료된 모델은 설명이 손상돼도 이름과 메모를 바꿀 수 있다. 직접 삭제와 자동 정리 때에는 기존 보호 조건을 확인하고 결과를 읽지 못한 사유를 남긴다. 보관 수 1개로 새 학습을 마치고 손상된 이전 후보가 삭제되는지 확인했다.

이어 학습과 탐색, 학습 설정에서 설명이 정상이어도 학습 조건이나 가중치가 없으면 422 `invalid_options`로 안내한다. 설명이 손상되면 409로 거부한다. 검출 타일과 자동 분할 타일의 겹침 폭은 0 이상, 타일 크기 미만이어야 한다. 수동 분할은 겹침 없이 처리하는 이전 방식도 허용한다. 이상 탐지의 학습 사진 목록이나 패치 모델의 엔진 정보가 손상되면 패키지 생성을 거부한다.

설명 캐시는 1,024개까지 보관하고 검사한 `paths`와 `rows`는 제외한다. 패키지의 학습 수량과 이전 학습 사진의 출처 대조에만 원래 목록을 다시 읽는다. 개발 서버에서 합성 이상 탐지 프로젝트 한 개에 학습 사진 2만 건의 경로와 행을 넣었다. 완료 상태를 대신 반환하는 시험 환경에서 첫 요청 후 6회 중앙값을 측정했다. 부하는 1·5·15분 기준 2.21/2.22/1.37이었다.

| 요청 | 제공된 기준(ms) | 2차(ms) |
|---|---:|---:|
| 홈 | 22 | 10.42 |
| 프로젝트 목록 | 19 | 9.18 |
| 프로젝트 | 20 | 11.28 |
| 모델 목록 | 27 | 5.85 |
| 다른 후보 지정 미리보기 | 60 | 21.44 |
| 운영 모델 결과 | 41 | 12.24 |

### 2차 검증

개발 서버 `mvr`에서 시험 커밋의 24개 파일을 각각 별도 프로세스로 실행했다. 동시에 최대 4개까지 실행해 **528건 통과, 4건 건너뜀, 2건 예상 실패, 실패 0건**을 확인했다. 건너뛴 항목은 선택 사항인 문자 인식 3건과 회전 검출 1건이다. 예상 실패는 1차와 같다. 임시 측정 시험 1건은 합계에서 제외했다. 모든 시험이 종료됐고 작업 폴더에는 확인용 셸만 남았다. 이번에는 웹과 전체 백엔드를 실행하지 않았다. 호스팅 검증은 통합 담당자가 진행한다.

<details>
<summary>2차 파일별 결과</summary>

| backend/tests/ | 통과 | 건너뜀 | 예상 실패 |
|---|---:|---:|---:|
| test_api_v2.py | 34 | 0 | 1 |
| test_api_v2_lifecycle.py | 12 | 0 | 0 |
| test_assistant_settings_preview.py | 36 | 0 | 0 |
| test_candidate_before_its_answer.py | 12 | 0 | 0 |
| test_crosscheck_good_label_seams_2026_12_26.py | 19 | 0 | 1 |
| test_damaged_results_pages_2026_12_25.py | 108 | 0 | 0 |
| test_evaluation_metadata_callsite_scope.py | 6 | 0 | 0 |
| test_good_label_readers_2026_12_24.py | 5 | 0 | 0 |
| test_isolated_worker_imports.py | 2 | 0 | 0 |
| test_legacy_model_inputs.py | 10 | 0 | 0 |
| test_model_files_unreadable_2026_12_27.py | 42 | 0 | 0 |
| test_ocr_family.py | 14 | 3 | 0 |
| test_older_anomaly_inputs_after_a_move_2026_12_24.py | 22 | 0 | 0 |
| test_python_compatibility.py | 1 | 0 | 0 |
| test_quality_review_share.py | 10 | 0 | 0 |
| test_service_text_encoding.py | 5 | 0 | 0 |
| test_team_contents_names_2026_12_23.py | 5 | 0 | 0 |
| test_training_from_nothing.py | 42 | 0 | 0 |
| test_training_rounds.py | 25 | 0 | 0 |
| test_v2_hardening_contract.py | 21 | 0 | 0 |
| test_v2_model_kinds.py | 23 | 0 | 0 |
| test_v2_oriented.py | 21 | 1 | 0 |
| test_v2_training_options.py | 52 | 0 | 0 |
| test_yolox_scratch_start.py | 1 | 0 | 0 |

</details>

<details>
<summary>2차 수정 중 대역과 시험 자료를 고친 이유</summary>

기존 시험에서 학습 완료를 대신 반환하는 함수가 새 인자 `require_files`를 받지 못했다. 개발 서버에서 해당 파일은 99건 통과, 9건 실패했다. `-p no:mv_free_apps`로 아래 9건을 다시 실행해 같은 오류를 확인하고 대역 함수의 인자를 맞췄다.

```
backend/tests/test_damaged_results_pages_2026_12_25.py::test_a_damaged_model_can_be_deleted[classification]
backend/tests/test_damaged_results_pages_2026_12_25.py::test_a_damaged_model_can_be_deleted[detection]
backend/tests/test_damaged_results_pages_2026_12_25.py::test_a_damaged_model_can_be_deleted[segmentation]
backend/tests/test_damaged_results_pages_2026_12_25.py::test_a_damaged_model_can_be_deleted[anomaly]
backend/tests/test_damaged_results_pages_2026_12_25.py::test_deleting_another_model_ends_and_the_cleaning_runs[input]
backend/tests/test_damaged_results_pages_2026_12_25.py::test_deleting_another_model_ends_and_the_cleaning_runs[all]
backend/tests/test_damaged_results_pages_2026_12_25.py::test_deleting_another_model_ends_and_the_cleaning_runs[rows]
backend/tests/test_damaged_results_pages_2026_12_25.py::test_deleting_another_model_ends_and_the_cleaning_runs[metrics]
backend/tests/test_damaged_results_pages_2026_12_25.py::test_deleting_another_model_ends_and_the_cleaning_runs[item]
```

교차 시험은 18건 통과, 1건 예상 실패, 1건 실패했다. `backend/tests/test_crosscheck_good_label_seams_2026_12_26.py::test_patch_forecast`는 플러그인을 꺼도 409가 반환됐다. 정상 패치 모델을 대신하는 시험 자료에 엔진 이름과 입력 크기를 기록하고 빈 그래프를 대역 파일로 바꿨다. 검증 조건은 그대로 유지했다.

</details>

## 1차 수정에서 읽는 곳

아래는 제품 커밋 기준 행 번호다. 별도 표기가 없는 파일은 `backend/api/v2/`에 있다.

| 파일과 행 | 처리 |
|---|---|
| model_description.py 35–133, 154, 183, 206 / stored_results.py 370, 426, 455, 546, 562, 577 | 종류·엔진별 필드, 값과 범위, 파일 존재를 검사한다. 판정 중에는 확보한 바이트만 쓴다. 디스크에서 읽은 정상본은 파일 및 링크 대상의 식별 정보가 같을 때만 재사용하고 복사본을 준다. |
| routes.py 301, 329, 560, 587, 2803, 2826, 3020, 3126, 3175, 3290, 3385, 3474, 3500, 3638, 3806, 3851 | 프로젝트의 자동 합격을 보류한다. 모델별 조회·판정·기준 변경에서는 확인된 설명만 쓴다. |
| home_summary.py 120, 219 / training_options.py 1633–1647 / display_names.py 150 / response_models.py 823 | 홈에서 재학습을 안내한다. 목록에는 이름·기록을 남기고 평가 수치는 비운다. |
| designation.py 311, 689, 745, 753, 893 / backend/team_upgrade_precheck.py 45 / store.py 168, 175 | 이전 모델의 수치는 미확인으로 남긴다. 새 지정 전에 검사하고 승인 확인에 같은 설명을 넘긴다. 손상된 프로젝트 이름표도 거부한다. |
| inspection.py 374, 390, 1074, 1457, 1486, 1507, 1585, 2047, 2063, 2083 / inspection_evidence.py 41 / line_inference.py 179, 237 | 검사 시작·실시간 재개·판정 기준·라인 요청에서 확인한다. 파일 대조와 라인의 필수 기준 읽기는 유지했다. |
| backend/engine/의 getitune_runtime.py 37, 43 / getitune_detection.py 39, 59 / segmentation_runtime.py 63, 76 / patch_runtime.py 26, 44 / patchcore_runtime.py 43, 46 | 폴더와 메모리의 설명 모두 같은 검사를 거친다. 두 이상 탐지 엔진은 patchcore-input.json과 patchcore.onnx를 공유한다. |
| calibration.py 685 / classification_assessment.py 126 / evaluation_charts.py 161, 292 / explanations.py 75, 303 / automatic_training.py 260 | 검사된 분류기에서만 문턱값·양품·클래스를 읽는다. 근거 사진은 기존 표시 불가 응답을 쓴다. |
| packages.py 236, 257, 289, 309, 318 / segmentation.py 398, 431 / patch_family.py 18, 125 / enhancement.py 208 / localization_gate.py 42 | 내보내기·예측에 필요한 값이 없으면 거부한다. 평가의 근거가 없으면 미확인으로 남긴다. |
| field_evidence.py 1496 / label_names.py 209 / model_timing.py 375 / training_curves.py 203 | 학습 사진의 출처를 확정하지 않는다. 참고용 이름·시간·학습 회차는 생략한다. |
| routes.py 2084, 2314 / training_preparation.py 183 / training_options.py 993, 1343, 1511 / search_jobs.py 216 | 이어 학습·후보 비교에 앞서 원본 모델과 학습 조건을 확인한다. |
| backend/api/routes_ 접두어가 붙은 automated_training.py 150, evaluation.py 217·277·393·1364, flowchart.py 674, label_suggestions.py 204, model_catalog.py 37, model_comparisons.py 128, provenance.py 81, training.py 1946·2024 | 이전 API도 설명을 직접 해석하지 않는다. 참고 목록은 생략하고 필수 파일은 기존 HTTP 오류 방식으로 거부한다. |

## 재현과 결과

개발 서버에서 합성 프로젝트와 완료 기록을 사용했다. 첫 네 숫자는 홈, 프로젝트 목록, 프로젝트, 모델 목록 순이다. 기준의 재현용 준비 코드는 학습 완료를 대신 처리한다. 최종 시험은 모델 사용 가능 여부와 거부 처리를 실제 경로로 확인한다.

| 손상 | 기준에서 관찰 | 수정 후 |
|---|---|---|
| 분류 설정 잘림·배열 / 그래프만 남음 / classes 또는 passGate가 null | 200·500·500·500. 누락·null은 지정 미리보기도 500 | 모두 200, 해당 모델만 사용 불가 |
| 검출 labels가 null 또는 [null] | 네 곳 모두 200으로 제보한 오류는 재현되지 않았다. 사용 불가 표시도 없었다. | 모두 200, 해당 행에 안내 |
| 분할에서 여는 대괄호 10만 개 | 200·409·409·500, 해당 미리보기 500 | 모두 200, 해당 모델 사용 거부 |
| 이상 탐지 targetReviewShare가 문자열·객체 | 200·500·500·200 | 모두 200, 해당 행에 안내 |
| 공통 표의 누락·폴더·빈 파일·잘림·잘못된 인코딩·배열·문자열·숫자·null·true·빈 객체·깊은 중첩·400자리 수·NaN 및 필드별 누락·오형식 | 최초 회귀 시험 10건 모두 실패. 첫 실패 이후의 조합은 기준에서 개별 계수하지 않았다. | 분류·검출·분할·패치·이상 탐지 두 방식에서 조회 200, 결과·지정·검사·라인 409 또는 재검. 변경 후 실시간 두 번째 사진은 model_files_changed로 재검 |

기준에서 홈 자체의 500은 보지 못했다. 수정 후 홈과 목록에 해당 프로젝트가 남고 다른 프로젝트의 응답은 같으며 정상 모델로 교체할 수 있음을 따로 확인했다. 모델별 결과·차트·보고서·패키지·이어 학습은 409 model_not_ready, 판정 근거는 available=false와 사유를 확인했다.

## 정상 프로젝트 20개

개발 서버에서 프로젝트마다 운영 분류기와 후보를 하나씩 두고 준비 후 `io.open`을 셌다. 괄호는 그중 model_meta.json이다. 기준과 수정본의 1·5·15분 부하는 각각 1.68/1.32/2.03, 1.83/1.78/1.87이었다. 마지막 열은 페이지마다 설명 캐시만 비워 다시 요청했다.

| 요청 | 기준 | 수정 | 수정 후 캐시 비움 |
|---|---:|---:|---:|
| 홈 | 546 (60) | 486 (0) | 340 (20) |
| 프로젝트 목록 | 340 (40) | 300 (0) | 320 (20) |
| 프로젝트 | 20 (2) | 18 (0) | 19 (1) |
| 모델 목록 | 34 (6) | 22 (0) | 24 (2) |
| 지정 미리보기 | 93 (18) | 67 (0) | 69 (2) |

응답 전체를 비교했다. 생성한 프로젝트 ID를 같은 기호로 치환한 뒤 생성 시각과 그 시각이 들어간 모델 표시명만 달랐다. 캐시를 비운 뒤에는 다섯 응답 모두 완전히 같았다. 반복 요청은 다른 캐시도 영향을 주므로 열 차이를 속도 개선으로 해석하지 않는다.

## 1차 검증

모든 실행은 개발 서버의 `mvr`에서 파일당 한 프로세스로 진행했다. 각 파일의 마지막 결과이며 건너뜀과 실패는 각각 0건이다. 새 시험(88.53초), API 및 교차 시험은 제품 최종 커밋에서 실행했고 나머지는 아래에 기재한 개발 중 실행 결과다.

| backend/tests/ | 통과 | 예상 실패 |
|---|---:|---:|
| test_model_files_unreadable_2026_12_27.py | 24 | 0 |
| test_damaged_results_pages_2026_12_25.py | 108 | 0 |
| test_crosscheck_good_label_seams_2026_12_26.py | 19 | 1 |
| test_api_v2.py | 34 | 1 |
| test_good_label_readers_2026_12_24.py | 5 | 0 |
| test_evaluation_metadata_callsite_scope.py | 6 | 0 |
| test_python_compatibility.py | 1 | 0 |
| test_service_text_encoding.py | 5 | 0 |
| test_isolated_worker_imports.py | 2 | 0 |
| test_team_contents_names_2026_12_23.py | 5 | 0 |

- 합계 209건 통과. G8·G10만 예상 실패 표시를 제거했다. 기존 `backend/tests/test_crosscheck_good_label_seams_2026_12_26.py::test_rename_stored`와 `backend/tests/test_api_v2.py::test_estimate_after_done_before_the_ledger_commits`는 예상 실패로 남아 있다.
- 웹은 `npm run typecheck`, `npm run lint` 통과. `npm test`는 ModelsPanel.test.tsx 포함 308개 파일 2,870건 통과, 실패·건너뜀 0건. 세 생성기 generate_api_types.py, generate_web_api_types.py, generate_assistant_coverage.py를 실행했고 web/src/api/generated.ts만 바뀌었다.
- 임시 팀 서버에서 합성 학습 기록으로 Playwright 1건 통과. 1366×768과 1920×1080 원본에서 홈의 합격 보류와 다시 학습 안내, 운영 모델의 중지 표시·정상 행·빈 지정 이력, 결과 화면의 복구 안내를 확인했다. 겹치거나 잘린 안내가 없었다. 캡처와 임시 코드는 저장소 밖에 두었다.
- 실행 이력은 손상 결과 시험 85015416f, 양품 이름표 및 평가 호출 위치 시험 d9b3ff9cc 작업본, 호환성·문자·격리 가져오기 시험 d9b3ff9cc~ebc88feee 작업본, 백업 이름 시험 ebc88feee이다. 웹 단위 시험은 d54afb923 작업본, 최종 화면은 c5dca13ec에서 확인했다.
- 시작한 서버 4070887, 4098384, 4099817, 4147910은 모두 종료했다. 시험과 생성기도 끝났다. 작업 폴더에는 확인용 셸만 남은 것을 확인하고 mvr --drop을 완료했다.

<details>
<summary>개발 중 재현과 재실행</summary>

기준에서 먼저 실패한 시험은 다음 10건이다. 최종 파일에는 새 시험을 추가했다.

```
backend/tests/test_model_files_unreadable_2026_12_27.py::test_candidate_beside_a_whole_model[anomaly]
backend/tests/test_model_files_unreadable_2026_12_27.py::test_pages_and_admission[segmentation]
backend/tests/test_model_files_unreadable_2026_12_27.py::test_candidate_beside_a_whole_model[classification]
backend/tests/test_model_files_unreadable_2026_12_27.py::test_pages_and_admission[detection]
backend/tests/test_model_files_unreadable_2026_12_27.py::test_candidate_beside_a_whole_model[patch]
backend/tests/test_model_files_unreadable_2026_12_27.py::test_candidate_beside_a_whole_model[segmentation]
backend/tests/test_model_files_unreadable_2026_12_27.py::test_pages_and_admission[classification]
backend/tests/test_model_files_unreadable_2026_12_27.py::test_pages_and_admission[anomaly]
backend/tests/test_model_files_unreadable_2026_12_27.py::test_candidate_beside_a_whole_model[detection]
backend/tests/test_model_files_unreadable_2026_12_27.py::test_pages_and_admission[patch]
```

- 초기 교차 시험 17건 통과, 예상 실패 1건, 실패 2건은 `backend/tests/test_crosscheck_good_label_seams_2026_12_26.py::test_catalogue_labels`, `backend/tests/test_crosscheck_good_label_seams_2026_12_26.py::test_checkpoint_replay`다. 수정 후 플러그인 없이 두 건 통과, 전체 파일도 위와 같이 통과했다.
- 임시 진단 `backend/tests/test_fx_labels.py::test_trace[False]`와 `backend/tests/test_fx_labels.py::test_trace[True]`에서 이름표 오류를 확인했다. 초기 `backend/tests/test_fx_probe.py::test_open`은 앞 시험이 남긴 손상 때문에 실패했다. 복원 후 기준 5건과 수정본 5건 통과. 최종 측정에서는 시험 순서에 따라 다른 프로젝트가 섞인 회차를 제외하고 test_open 단독 1건으로 20개를 확인했다.
- 첫 웹 단위 시험에서 `src/screens/train/ModelsPanel.test.tsx > 파일을 읽을 수 없는 모델에만 결과 화면과 같은 안내를 표시하고 지정과 비교를 막습니다` 한 건이 준비 자료 누락으로 실패했다(2,869건 통과). 수정 후 전체 두 차례 통과. 임시 `e2e-team/fx-screen.spec.ts › 파일을 읽을 수 없는 운영 모델`은 최초 통과, 변경 중 이전 화면이 표시된 회차 1건 실패, 다시 빌드해 두 번 통과했다.
</details>

## 남은 범위

- 1차 검증에서는 실제 가중치 학습·추론을 실행하지 않았다. 엔진이 기록된 그래프의 누락·폴더·빈 파일은 검사하지만 목록에서 바이너리 내부를 해석하지 않는다. 내용 대조와 로드는 기존 model_binding 및 실행기에 맡겼다.
- 과거 best_model.pt는 설명이 없을 수 있고 검출기는 classes를 기록하므로 labels는 있을 때 검사한다. 별도 학습 프로세스의 입력 및 지정 제외 영역은 변경하지 않았다.
