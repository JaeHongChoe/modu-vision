# 평가가 근거로 쓰이는 범위

2026년 12월 29일. 출발점은 `069923f06a`다. 자동 합격을 막은 첫 배포의 잠금은 바꾸지 않았다.

자동 합격에는 여섯 가지 근거를 모두 확인해야 한다. 화면에서는 바뀐 근거가 있거나 측정한 모델 파일을 전혀 알 수 없을 때 이전 평가라고 밝힌다. 업데이트 때 적은 파일 목록은 변경이 아니다. 같은 파일과 지금의 시험 사진·정답·양품·판정 기준·검사 영역으로 다시 평가한 결과는 그 날짜로 보여 준다. 이때도 자동 합격을 정하려면 다시 학습해야 한다.

## 누가 무엇을 대조하는가

[병합 기록](merge-evaluation-2026-12-28.md)의 여섯 묶음을 따라 읽었다. 아래 표는 각 함수가 맡는 질문이다. ●는 직접 대조하거나 기록하는 값, ◇는 다른 함수가 확인한 답을 쓰는 값, —는 그곳에서 묻지 않는 값이다. ‘기준’ 열은 판정 기준과 검사 영역을 묶었다. 둘 가운데 하나만 묻는 곳은 괄호로 구분했다. 사진 열에서 원본 바이트 확인과 이미 확인해 둔 내용 해시 대조를 구분했다.

|읽거나 쓰는 곳|모델 파일|사진|확정 이름표|양품|기준|방향|
|---|---|---|---|---|---|---|
|model_manifests.freeze (사진 해시와 당시 설정), model_state|—|●|●|●|●|●|
|recorded_photos, compared (대조 대상과 장수)|—|●|—|—|◇ 영역|◇|
|prove, prove_inputs, frozen_difference (실제 원본과 학습용 사본)|—|●|—|—|● 영역|●|
|prove_originals|—|●|—|—|—|—|
|evaluation_labels, changes (표시할 이름표와 변경 이력)|—|◇|●|—|—|—|
|compare_inputs (저장할 때의 사진 해시와 검증·시험 정답)|—|●|●|●|● 영역|—|
|reevaluation_inputs, compare_later (기록한 놓침을 포함한 시험 대상과 제외 사유)|—|●|●|●|●|◇|
|model_binding.current_evaluation (오늘의 시험 수치)|●|◇|◇|◇|◇|●|
|evaluation_orientation._manifest, _recorded|—|●|—|—|● 영역|●|
|_answers, stands (방향 확인 기록과 평가 날짜)|—|◇|—|—|—|●|
|automatic_training.evaluation_rows, rows_after_a_move|—|◇|●|—|◇ 영역|◇|
|routes.record_training_files, record_training, model_binding.note_training|●|—|—|—|—|—|
|routes._evaluate, _evaluate_classes|●|◇|◇|—|◇|●|
|model_files.measured, digests, bundle|●|—|—|—|—|—|
|model_binding.evaluation_files, fingerprint, matches, unchanged, pass_stop|●|—|—|—|—|—|
|training_options._saved_results (가져오기), recorded_role_state (당시 이름표)|—|◇|◇|◇|◇|—|
|evaluation_jobs.evaluated (일감 공유), basis, kept, keep (모델 파일과 학습 기록 번호, 합격선)|●|◇|◇|◇|●|◇|
|stored_results.row, file, _marks (형식과 변경 표시), result_agreement.check (저장값 사이의 일치)|◇|◇|◇|—|◇|—|
|stored_results.detector, Detector.identity, unchanged, measurement, _usable|●|● 목록|◇|—|◇ 합격선|—|
|Detector._read_evaluation, recorded_evaluation, saved_evaluation|◇|◇|◇|—|● 합격선|—|
|Detector.evaluation_rows|—|●|●|—|◇ 영역|◇|
|model_binding.threshold_evaluation, note_measurement, _measurement|●|◇|◇|—|● 합격선|—|
|localization_gate._recorded_evaluation, recorded_refusal, with_refusal, inspection_refusal|◇|◇|◇|—|● 합격선|—|
|localization_gate.policy, classification_gate.unlearned_defect|◇|—|●|◇ 분류|● 합격선|—|
|classification_assessment.read, classification_gate.policy|◇|◇|◇|●|● 합격선|◇|
|missed_evidence.keep_misses|—|●|●|●|◇|—|
|designation._segmentation_evaluation, _at_criterion_in_use, _test_or_validation|◇|◇|◇|◇|● 합격선|—|
|designation.stored_pass_facts, model_criterion, operating_criterion|◇|◇|◇|◇|◇|◇|
|field_learning.comparison_stands (현장 비교), inspection_region.pass_context (영역에 맞는 평가)|◇|◇|◇|◇|●|◇|
|listed_use._version, read, fill, _dense (목록에서만 재사용)|◇|◇|◇|◇|◇|◇|
|model_use.listed, display, from_evaluation (표시), home_summary (첫 화면)|◇|◇|◇|◇|◇|◇|
|later_results (다시 평가한 기록)|◇|◇|◇|◇|◇|◇|
|report_tables.model_rows, rows_for_model, _unproven_model, report_cover (보고서)|◇|◇|◇|◇|◇|◇|
|routing_forecast, pass_progress.conditions|◇|◇|◇|◇|◇|◇|
|field_evidence.configuration, word (현장 확인이 속하는 기준과 놓침)|—|◇|◇|●|● 합격선|—|
|pass_stops, line_inference, notice_follow, live_copies (내보내기 전 재확인)|◇|◇|◇|◇|◇|◇|
|drift_reference (비교에 쓸 기준 분포)|◇|◇|◇|◇|◇|◇|

표의 ◇는 저장된 수치만으로 효력을 판정할 수 있다는 뜻이 아니다. 예컨대 `result_agreement`가 장수와 사진별 정답이 맞다고 해도, 지금 파일과 같은지는 `model_binding`에서 따로 확인한다. 목록의 파일 확인은 `listed_files.listing()` 안에서만 한다. 보고서의 이전 평가 표를 만드는 함수는 병합 기록과 달리 `report_tables`에 있다.

## 항목별 변경

- R327 a. `c41bf18dc5`에서 평가를 쓰기 전에 읽은 파일과 끝난 뒤의 파일을 대조했다. 서로 다르면 409와 `evaluation_files_changed`를 보낸다. 바뀐 뒤의 파일을 평가 전의 파일로 기록하지 않는다. 평가 후 교체한 파일과 지정 직전의 교체를 확인하는 경로는 이미 `5886a7fd51` 계열에 있었다. 시험은 `test_other_files_in_the_folder_are_a_change`, `test_files_that_change_between_the_dialog_and_the_designation_are_refused`다.
- R327 c. `3a51a9fb70`에서 검출 결과의 최신 평가 시각과 합격선, 장수를 작은 평가에도 반영했다. 동시에 다른 기록이 저장되면 덮어쓰지 않는다. 분류의 학습 당시 사진별 답은 정답 수정 화면에 남긴다.
- R372 a, b. `3a51a9fb70`에서 비교 키에 학습 당시와 현재의 양품 구분을 함께 넣었다. 이전 키는 다시 계산한다. 지정 미리보기는 지금의 양품 구분으로 다시 셀 수 없으면 과거 후보의 0을 가져오지 않는다.
- R342. 같은 커밋에서 이상 탐지의 시험 평가를 기다리는 중에도 검증에서 정한 합격선을 미리 보인다. 검증 자료도 읽을 수 없다면 합격선을 지어내지 않는다.
- R314 a, b, e. `71cbc2e0e2`에서 검출의 같은 합격선을 요청한 사람들이 일감을 공유하게 했다. 화면과 검사는 한 평가의 사진별 기록과 그 평가에서 뽑은 작은 집계를 읽는다. 사진이 없거나 바뀌어 실패하면 해당 사진과 학습 입력, 모델 파일의 변경 표시를 기억한다. 사람이 결과를 다시 요청하거나 입력이 바뀌면 다시 시도한다. 일시적인 실행 오류는 기존 재시도 간격을 따른다.
- R415. `b4d216a6f8`에서 검출은 확인한 박스가 있는 종류, 영역 분할은 표시한 사진이 있는 종류를 학습한 종류와 비교한다. 빈 이름표만 추가하면 보류하지 않는다.
- R417 a, c와 마지막 항목. `b4d216a6f8`에서 새 불량 종류가 생겨 합격을 보류해도 판정 점수와 합격선이 있으면 같은 현장 집계에 연결했다. 보류 중 놓침은 세고 유리한 근거는 주지 않는다. 기존 원장은 `stored_evidence_recounted_added_label`로 한 번 다시 센다. 저장 직전의 재확인은 `e6ed035ac4`의 `inspection.hold_pass`와 `line_inference.record_line`이 이미 맡는다.

## 보수적으로 정한 것

- 사진은 평가에 들어간 검증·시험 사진을 기준으로 한다. 새 사진이 들어왔다는 사실만으로 이 기록을 없애지 않는다. 이름만 바꾼 경우는 변경 이력을 따르고, 수정 요청 중인 정답은 확정 전 값을 따른다. 새 불량 종류는 이 비교와 별도로 운영 합격을 보류한다.
- `206a2c2cfa`, `dd8a82b74a`에서 사진 목록을 저장할 때와 학습 입력을 처음 등록할 때 원본 해시·확정 정답·양품을 대조한다. 이 대조 결과와 학습 시 적용한 영역의 해시는 `upgrade_changes.RECORDS`에 등록한 `evaluationInputs`에 학습 입력 기록별로 둔다. 이전 설치에는 시작할 때 채운다. 판정할 때 검사 영역을 다시 대조한다. 원본을 프로그램 밖에서 바꾼 경우 사진 목록이 재색인되기 전까지는 목록의 해시만 안다. 평가를 새로 만들 때는 원본과 사본을 확인한다.
- `4b6573fd49`에서 처음에는 확인 중이거나 업데이트에서 적어 둔 파일에도 수치를 보류했다. 두 번째 검토에서 이 경우를 나누었다. 목록이 직접 파일을 읽지 않도록 기존의 `listed_files`를 이용한다. 재시도 대기는 서버 프로세스 안에서만 기억한다. 서버를 다시 시작하면 실패한 근거를 한 번 더 확인할 수 있다.

## 처음 실패한 시험

모두 개발 서버 mvr에서 실행했다. 같은 실패를 여러 번 나열하지 않기 위해 첫 실행별로 묶었다.

### 출발점 069923f06a에 새 시험을 올려 10 통과, 11 실패

- `backend/tests/test_evaluation_identity_2026_12_29.py::test_measured_bytes[during-oriented]`
- `backend/tests/test_evaluation_identity_2026_12_29.py::test_measured_bytes[during-anomaly]`
- `backend/tests/test_evaluation_identity_2026_12_29.py::test_only_one_measurement_even_when_a_photo_asks`
- `backend/tests/test_evaluation_identity_2026_12_29.py::test_anomaly_threshold_while_the_job_runs`
- `backend/tests/test_evaluation_identity_2026_12_29.py::test_measured_bytes[during-detection]`
- `backend/tests/test_evaluation_identity_2026_12_29.py::test_a_new_confirmed_defect_holds_a_spatial_model[segmentation]`
- `backend/tests/test_evaluation_identity_2026_12_29.py::test_hold_keeps_the_scored_rule`
- `backend/tests/test_evaluation_identity_2026_12_29.py::test_a_new_confirmed_defect_holds_a_spatial_model[detection]`
- `backend/tests/test_evaluation_identity_2026_12_29.py::test_measured_bytes[during-patch]`
- `backend/tests/test_evaluation_identity_2026_12_29.py::test_measured_bytes[during-segmentation]`
- `backend/tests/test_evaluation_identity_2026_12_29.py::test_failed_cutoff_waits_for_a_changed_input`

### b4d216a6f8에서 범위를 좁혀 7 통과, 4 실패, 22 제외

- `backend/tests/test_evaluation_identity_2026_12_29.py::test_a_new_measurement_replaces_the_displayed_counts`
- `backend/tests/test_evaluation_identity_2026_12_29.py::test_anomaly_threshold_while_the_job_runs`
- `backend/tests/test_evaluation_identity_2026_12_29.py::test_no_candidate_zero_after_a_role_change`
- `backend/tests/test_evaluation_identity_2026_12_29.py::test_the_comparison_key_names_the_good_role`

### 수정 도중 기존 회귀 시험을 포함해 477 통과, 4 실패

- `backend/tests/test_detector_measurement_2026_12_23.py::test_the_validation_photos_hold_the_operating_detector_at_another_threshold_too`
- `backend/tests/test_certifying_cohort_2026_12_22.py::test_a_detector_without_test_photos_cannot_certify`
- `backend/tests/test_certifying_cohort_2026_12_22.py::test_the_stored_detection_evaluation_is_measured_on_the_test_photos`
- `backend/tests/test_model_bundle_2026_12_22.py::test_another_threshold_is_evaluated_once_and_its_counts_are_not_read_from_the_folder`

정리 플러그인을 끄고 개발 서버에서 위의 네 경우와 새 시험을 실행했다. 이전 실행 뒤 작은 집계를 처음부터 돌려주도록 고친 검증 사진 시험은 통과했다. 같은 코드에서 플러그인에 따른 차이는 확인되지 않았다. 39건 통과, 4건 실패했다.

- `backend/tests/test_evaluation_identity_2026_12_29.py::test_a_hold_keeps_the_miss_until_after_the_label_is_removed[during]`
- `backend/tests/test_certifying_cohort_2026_12_22.py::test_the_stored_detection_evaluation_is_measured_on_the_test_photos`
- `backend/tests/test_certifying_cohort_2026_12_22.py::test_a_detector_without_test_photos_cannot_certify`
- `backend/tests/test_model_bundle_2026_12_22.py::test_another_threshold_is_evaluated_once_and_its_counts_are_not_read_from_the_folder`

- `574f908dd5`에서 다른 합격선의 파일에 손상이 있어도 지금 요청한 다른 합격선의 평가를 새로 만들 수 있게 했다. 같은 합격선에서 손상된 기록은 여전히 거절한다. 시험에서 파일이 하나도 없던 검출기에는 최소 파일을 두었다.
- R417 판정 도중의 재검은 첫 실행에서 놓침이 0으로 남았다. `032e4d763`에서 저장 직전에 새 종류로 막힌 경우도 그 사유를 판정 기록에 남겨 합격을 보류하고 집계했다. 과거 기록에 판정 기준으로만 남은 보류 사유도 읽는다.
- `61ba5232e`에서 검출의 정상 대조군은 사진 목록에 시험·검증 정답도 등록하게 했다. `030dd098a`, `3c48bec20`에서 영역 분할 시험의 대역에 파일을 두었다. 두 번째 변경 전에 `backend/tests/test_evaluation_after_a_move_2026_12_25.py` 245줄 들여쓰기 오류로 한 번 수집을 중단했다.
- `89b19d935`와 `1b66f6fa4`에서 결과를 이전 평가로 접고 시각을 적었다. API 형식 두 종류를 생성했다. mvr 생성기 3개는 각각 일치했다. 첫 웹 실행에서는 작업 폴더에 의존성이 없어 명령 3개가 시작하지 못했다. 설치 후 mvr 타입 검사와 린트는 통과했고 단위 시험 334개 파일에서 3,008건 통과, 1건 실패했다. `src/styles/hygiene.test.ts > 전역 스타일 위생 > className 문자열이 정의되지 않은 클래스를 쓰지 않는다`에 맞춰 기존 접기 모양을 사용했다.

## 개발 서버에서 다시 확인

- mvr에서 `backend/tests/test_{evaluation_identity_2026_12_29,weak_model_no_pass_2026_12_25,detector_measurement_2026_12_23,certifying_cohort_2026_12_22,model_bundle_2026_12_22,edge_labels_2026_12_27,evaluation_after_a_move_2026_12_25,region_segmentation_copy_2026_12_25,upright_everywhere_2026_12_22}.py`를 통째로 실행했다. 180건 통과, 1건 실패, 생략 없음. `backend/tests/test_edge_labels_2026_12_27.py::test_the_labels_of_the_photos_are_counted_at_each_reading_and_never_stored`는 정리 플러그인을 끄고도 같은 1건이 실패했다. 이상 탐지에서 사진 배정을 마치기 전과 후의 양품·불량 장수를 이름표 목록에 반영한 것이 원인이다. `eaf86fd037`에서 두 고정 역할은 새로 추가되는 불량 종류와 분리했다.
- 위 실행에서 새 시험 39건이 모두 통과했다. 분류, 패치 분류, 이상 탐지, 검출, 영역 분할, 회전 박스의 평가 전·중·후 교체 18건을 포함한다. 회전 박스와 검출은 같은 검출기의 다른 설정이다. 검출의 동시 요청 4건과 뒤따르는 검사에서 평가 1회를 확인했다. 열린 화면에서 600초가 지난 것으로 해도 사라진 사진을 다시 요청하지 않았다. 결과 조회로 재시도했고 사진이 돌아온 경우도 다시 시도했다. 라인은 화면에서 아직 평가를 마치지 않았을 때 0.5초 제한으로 요청해 재검과 시간 초과 사유를 확인했다. 사진 판정 중 새 불량 종류가 생겼을 때와 처음부터 있었을 때 모두 재검 뒤 사람이 불합격으로 확인하면 놓침 1건이 남았다.
- 여섯 조건은 분류 모델에서 1개씩 바꿨다. 결과, 목록, 첫 화면, 보고서의 근거, 지정 미리보기와 운영 기준, 도우미가 보는 프로젝트, 사진 한 장, 업로드, 폴더, 실시간 폴더, 라인 모두에서 현재 수치로 쓰거나 모델 합격을 내지 않는지 확인했다. 사진 내용 변경은 사진 목록의 SHA-256을 바꿔 검사했다. 실제 모델 학습과 별개로 네트워크 판정만 대역으로 둔 시험이다.
- mvr에서 브라우저 시작 전 빌드 한 번이 실패했다. 가상 오류 시험이 번역 표의 여러 형식 중 문자열만 있다고 가정했다. `99b2c849f1`에서 화면의 공통 오류 문장 함수를 거치게 했다.

### 화면과 원장

- mvr Playwright의 가상 프로젝트에서 결과, 모델 목록, 운영 모델 지정 창, 평가 도중 파일을 바꾼 오류 화면을 1366×768과 1920×1080으로 찍어 원래 크기로 보았다. 두 화면 모두 날짜와 이전 평가 문구가 보이고 이때는 숫자가 접혀 있었다. 아래 두 번째 검토에서 수정 목록과 함께 항상 펼쳐 두었다. 목록의 시험·검증 장수는 남고 현재 성능은 사라졌다. 지정 창에는 후보와 현재 모델 모두 놓친 불량이 ‘미측정’으로 나왔다. 보류 설명은 세 곳에서 반복되지만 작은 창에서도 입력란과 단추가 잘리지 않았다. 오류 화면은 저장하지 않은 이유와 다시 시도 단추를 보이고 수치는 보이지 않는다. 그림은 저장소에 넣지 않았다.
- mvr Playwright 첫 실행은 촬영용 2건 포함 38통과, 1실패였다. `e2e/orientation.spec.ts:103 › 평가 사진이나 확정한 이름표가 달라지면 결과와 목록은 이전 수치를 보류한다`가 접힌 영역 아래의 제목을 5개 찾아 실패했다. `9aa53181e`에서 해당 영역의 제목을 가리키게 했다. 이때 mvr의 가상 프로젝트 실행은 `web/e2e/{orientation,explanation,result-notices,evaluation-charts}.spec.ts` 37통과, 실패·생략 없음.
- 개발 서버 mvr `bench_scale_requests 4 --progress`는 60일, 모델 3개, 라인 판정 100,000건, 사람의 양품 확인 10,000건, 불합격 2,000건이다. 시작 시 1분·5분·15분 부하는 2.57·3.90·9.85였다. 재지정 0.0627초, 진행 상태를 포함한 예상 화면 1회 0.0525초(1분 부하 2.10, 기준 2초)였다. 전체 집계와 전체 진행 기록 읽기를 호출하면 실패하도록 한 상태에서 통과했다. 도구의 대역에는 학습 기록이 없어 변화 감지 기준을 만들 수 없다는 로그가 한 번 나왔다. 이 시간에는 실제 모델을 불러오는 비용이 없다.

### 첫 검토 때의 확인 범위

- 첫 검토의 확인 대상은 `9aa53181ee`다. mvr에서 API 형식 2종과 도우미 범위를 각각 `--check`로 대조했다. 3개 모두 일치했다. 웹 타입 검사와 린트 통과, 단위 시험 334개 파일에서 3,009건 통과, 실패·생략 없음. Playwright는 웹을 빌드해서 사용했다. 실제 서버의 `web/e2e-http/{result-fixes,training-facts}.spec.ts`는 mvr에서 23건 통과, 실패·생략 없음.
- 전체 백엔드 묶음은 실행하지 않았다. 변경 모듈과 함수, 저장 키와 사유를 다음과 같이 단어 단위로 찾고, 지정된 시험을 더해 중복을 뺐다. 호스팅에서 빠지는 파일들은 별도로 개발 서버에서 실행한다. 두 경로의 수를 합산하지 않는다.

~~~sh
git grep -l -w -E 'NO_VALID_CUTOFF|RECOUNT_REASON|UNSCORED|_at_criterion_in_use|_evaluate|_evaluate_classes|_evaluate_test|_failure|_failure_marks|_field_policy|_finish_detection|_model_passed|_model_results|_reevaluate|_refuse|_remember|_restore_direct_counts|_roles|_start_training|anomaly_evidence|answered|changed_during_evaluation|check_catalogue|classification_gate|classification_training|compare_inputs|comparisonScores|crossed_learned_labels|cutoff_remedy|designate|designation|display|evaluated|evaluatedFiles|evaluationFiles|evaluationInputs|evaluationOrientation|evaluationRequired|evaluation_files|evaluation_files_changed|evaluation_input_missing|evaluation_jobs|evaluation_not_upright|evaluation_orientation|fieldAssignment|field_evidence|forecast|freeze_policy|frozenResults|getitune_adapter|getitune_detection|hold_new_label|hold_pass|home_summary|idle|in_a_job|inputs_changed|inspection|keep|label_added_after_training|line_inference|listed|listed_evaluation|localization_gate|make_model|measuring|modelFiles|model_action|model_binding|model_criterion|model_files|model_manifests|model_results|model_use|note_measurement|patch_family|photoLabels|photo_labels|photo_pages|project_models|prove|readUpright|recipe|reconcile_pass_policy|record_line|recorded_evaluation|refusal|report_tables|routes|routing_forecast|saved_evaluation|segmentation_runtime|sentence|store|stored_evaluation_required|stored_evidence_recounted_added_label|stored_pass_facts|stored_results|thresholdEvaluation|threshold_evaluation|train|training_files|training_options|truth|unlearned_defect|upgrade_changes|validationMissed|validationPolicy|verdict|write_metadata' -- 'backend/tests/test*.py' 'integrations/tests/test*.py'
~~~

이때 mvr에 보낸 파일은 다음과 같다. 모두 `backend/tests/` 아래에 있다.

- 지정 및 새 시험 `bench_identity.py`, `test_evaluation_identity_2026_12_29.py`, `test_edge_labels_2026_12_27.py`, `test_upgrade_changes_2026_12_23.py`, `test_good_label_readers_2026_12_24.py`
- 엔진 `test_anomaly.py`, `test_anomaly_evaluation_evidence.py`, `test_api_v2_detection.py`, `test_api_v2_segmentation.py`, `test_detection.py`, `test_detection_operating_threshold.py`, `test_getitune_journey.py`, `test_patch_classification.py`, `test_segmentation.py`, `test_training_engine.py`, `test_v2_oriented.py`
- 공개 실행에서 빠지는 시험 `test_crosscheck_assistant_door_2026_12_25_names.py`, `test_crosscheck_deletion_2026_12_24.py`, `test_crosscheck_deletion_recheck_2026_12_24.py`, `test_crosscheck_deletion_recheck_2_2026_12_24.py`, `test_crosscheck_explain_merge_2026_12_28.py`, `test_crosscheck_good_label_seams_2026_12_26.py`, `test_crosscheck_integration_repairs_2026_12_27.py`, `test_crosscheck_rounds_sixth_2026_12_26.py`, `test_crosscheck_upgrade_merge_2026_12_28.py`, `test_review_security_third_2026_12_22.py`, `test_review_security_third_c_au_manual_a_mounted_2026_12_23.py`, `test_review_security_third_c_fx_deploy_1_2026_12_23.py`, `test_review_security_third_c_fx_evalinput_1_2026_12_23.py`, `test_review_security_third_c_fx_verdictout_1_2026_12_23.py`, `test_review_security_third_ft_adminops_1_2026_12_22.py`, `test_review_security_third_ft_upgradecmp_1_2026_12_22.py`, `test_review_security_third_fx_linehard_1_2026_12_22.py`, `test_review_security_third_fx_verdictout_1_2026_12_22.py`, `test_review_security_third_rc_explain_1_2026_12_22.py`, `test_review_security_third_rc_guard_1_2026_12_22.py`, `test_review_security_third_rc_line_1_2026_12_22.py`, `test_review_security_third_rc_perf_1_2026_12_22.py`

### 목록과 시점별 실행 기록

- 개발 서버 mvr에서 같은 검증 사진 2,000장을 본 검출 모델 30개를 만들고 모델 목록 첫 요청을 한 번씩 쟀다. 출발점에서 1.202초(1분·5분·15분 부하 29.80·13.62·8.95), `9aa53181ee`에서 0.332초(2.80·4.41·5.90)였다. 첫 시험은 1통과, 다음 시험은 아래 468건 중 1건이다. 부하가 다르고 한 번씩만 쟀으므로 빨라졌다고 결론 내릴 수 없다. 가중치를 읽는 작업의 완료 시간도 아니다.
- mvr에서 위에 나열한 파일을 `9aa53181ee`로 실행해 468건 통과, 7건 실패, 5건 생략, 예상된 실패 16건이었다. GPU 영역 분할 1건, 별도 회전 박스 실행 환경 1건, 승인된 사전 학습 파일이 필요한 CPU 학습 3건을 생략했다. 사전 학습 파일을 받지 않았다. 실패한 7건만 정리 플러그인을 끄고 다시 실행해 7건 모두 같은 곳에서 실패했다.

- `backend/tests/test_detection_operating_threshold.py::test_saved_localization_uses_serving_boundary_and_refreshes_override`
- `backend/tests/test_crosscheck_good_label_seams_2026_12_26.py::test_patch_forecast`
- `backend/tests/test_crosscheck_explain_merge_2026_12_28.py::test_f6_unsuitable_model_designates_without_reason`
- `backend/tests/test_crosscheck_explain_merge_2026_12_28.py::test_f1_replaced_spatial_weights_need_a_reason_and_cannot_pass`
- `backend/tests/test_crosscheck_explain_merge_2026_12_28.py::test_f3_designated_detector_beside_evaluation_disagrees_across_doors`
- `backend/tests/test_v2_oriented.py::test_a_rotated_model_is_designated_only_with_its_recorded_and_approved_weights[False]`
- `backend/tests/test_v2_oriented.py::test_a_rotated_model_is_designated_only_with_its_recorded_and_approved_weights[True]`

- `bf8e50872f`에서 시험에 빠진 검출 파일과 사진별 정답, 패치 모델의 측정 기록을 넣었다. 회전 박스는 사진 종류를 알 수 없는 빈 설정 대신 저장된 설정으로 검사했다. 파일을 바꾼 직후 목록에서는 뒷단 확인을 마칠 때까지 기다려 부적합 안내까지 확인했다. mvr에서 위 7건 중 6건 통과, 1건 실패였다. 남은 `backend/tests/test_crosscheck_explain_merge_2026_12_28.py::test_f6_unsuitable_model_designates_without_reason`은 이상 탐지 부분을 통과하고 분류에서 사유 없이 지정됐다. 플러그인을 끈 재실행도 분류에서 1건 실패했다.
- `9500762c56`에서 이전 버전의 파일을 업데이트 때 처음 확인한 경우에도 새로 지정할 때 사유를 받도록 했으나, 아래 1번에서 이 결정과 시험 변경을 취소했다. 파일 근거가 없는 평가는 지정할 때 후보·현재 모델의 현재 수치와 새 지정 기록의 검증 결과에서 뺀다. 과거 놓침을 사유로 물을 수는 있다.
- mvg 52329974562는 중간 시점 `2df4d91c83`에서 위 검색으로 고른 백엔드 751개와 연동 35개 파일을 한 번 요청했다. 중간 시점 이후 바뀐 코드와 공개에서 빠진 시험은 이 실행으로 확인할 수 없다.

- 중간 실행 mvg 52329974562는 공동 브랜치에서 한 번에 확인하기로 하여 요청에 따라 취소했다. 6묶음 중 2묶음은 취소됐고 4묶음이 수집 단계에서 실패했다. 받은 기록은 통과 0, 실패 0, 생략 0, 수집 오류 32건이다. 연동 시험에서 `modu_line` 등 모듈을 찾지 못했다. 수집 오류이므로 시험 함수 번호가 없으며 해당 파일 16개는 다음과 같다. 이 작업에서 호스팅을 다시 요청하지 않았다.

- `integrations/tests/test_client.py`
- `integrations/tests/test_collector.py`
- `integrations/tests/test_crosscheck_line_2026_12_22.py`
- `integrations/tests/test_doctor.py`
- `integrations/tests/test_faults.py`
- `integrations/tests/test_implicit.py`
- `integrations/tests/test_measure.py`
- `integrations/tests/test_mqtt_output.py`
- `integrations/tests/test_no_pass.py`
- `integrations/tests/test_no_photo_lost.py`
- `integrations/tests/test_opcua_security.py`
- `integrations/tests/test_part_code.py`
- `integrations/tests/test_protocols.py`
- `integrations/tests/test_received_result.py`
- `integrations/tests/test_rtsp.py`
- `integrations/tests/test_windows.py`

### 두 번째 검토 전 기존 화면과 읽기 시험

개발 서버 mvr에서 `test_evaluation_files_2026_12_25.py`, `test_evaluation_identity_2026_12_29.py`, `test_every_page_answers_as_the_doors_2026_12_26.py`, `test_one_checked_reading_2026_12_25.py`, `test_evaluation_orientation_2026_12_22.py`를 실행했다. 286건 통과, 61건 실패했다. 정리 플러그인을 끄고 해당 경우를 다시 실행해 5건 통과, 같은 61건 실패, 280건 제외였다. 목록이 파일을 확인하는 중의 응답을 확인 뒤 응답과 비교하는 경우가 많았다. 확인을 끝낸 뒤 비교하게 했다. 손상된 학습 기록의 경고를 앞세웠고, 정상으로 가정한 대역은 실제 측정한 모델 파일을 갖추게 했다. 양품을 바꿔서 전부 재검한다는 사실은 평가 수치가 없어도 보고서에 남겼다.

- `backend/tests/test_evaluation_orientation_2026_12_22.py::test_a_pass_given_before_the_photos_were_examined_is_held_wherever_it_leaves[False]`
- `backend/tests/test_evaluation_orientation_2026_12_22.py::test_no_photo_is_passed_without_a_person_on_an_affected_evaluation[False]`
- `backend/tests/test_evaluation_orientation_2026_12_22.py::test_no_line_photo_is_passed_without_a_person_on_an_affected_evaluation[False]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[own-detection-{}]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[frozen-anomaly-{}]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[frozen-detection-{}]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[own-classification-{}]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[frozen-segmentation-['test']]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[frozen-detection-5]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[frozen-segmentation-True]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[frozen-segmentation-5]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[frozen-detection-True]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[own-classification-5]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[own-detection-sixth]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[own-anomaly-{}]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[own-segmentation-[]]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[frozen-classification-{}]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[own-segmentation-True]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[frozen-anomaly-5]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[frozen-classification-sixth]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[own-anomaly-5]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[frozen-anomaly-['test']]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_a_deep_file_is_a_damaged_one[detection]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[frozen-segmentation-{}]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[own-detection-True]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[own-segmentation-5]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[own-segmentation-sixth]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[frozen-classification-['test']]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[frozen-detection-['test']]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[own-anomaly-[]]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[frozen-classification-5]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[own-anomaly-sixth]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[own-segmentation-{}]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[own-segmentation-['test']]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[frozen-classification-[]]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[frozen-detection-[]]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[own-anomaly-True]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[frozen-anomaly-[]]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_card_of_the_report_says_what_its_table_says[anomaly]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[own-detection-[]]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[frozen-anomaly-True]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_a_deep_file_is_a_damaged_one[anomaly]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_card_of_the_report_says_what_its_table_says[segmentation]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[own-classification-[]]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[own-classification-sixth]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[own-classification-True]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[frozen-segmentation-sixth]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_a_deep_file_is_a_damaged_one[segmentation]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[own-detection-['test']]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[frozen-anomaly-sixth]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[frozen-detection-sixth]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[own-detection-5]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[own-anomaly-['test']]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_a_deep_file_is_a_damaged_one[classification]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[frozen-segmentation-[]]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[frozen-classification-True]`
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_the_lists_with_a_split_of_another_form[own-classification-['test']]`
- `backend/tests/test_every_page_answers_as_the_doors_2026_12_26.py::test_the_report_and_the_forecast_of_a_project_without_a_good_label[patch]`
- `backend/tests/test_every_page_answers_as_the_doors_2026_12_26.py::test_the_report_and_the_forecast_of_a_project_without_a_good_label[classifier]`
- `backend/tests/test_every_page_answers_as_the_doors_2026_12_26.py::test_the_report_and_the_forecast_know_that_every_photo_is_asked[patch]`
- `backend/tests/test_every_page_answers_as_the_doors_2026_12_26.py::test_the_report_and_the_forecast_know_that_every_photo_is_asked[classifier]`

## 두 번째 검토에서 한 일

|순서|커밋|달라진 점|
|---|---|---|
|1|03927947bd|업데이트 때 파일을 적었다는 한 줄은 남긴다. 수치를 지우거나 그것만으로 지정 사유를 묻지 않는다. 자동 합격은 보류한다.|
|2|37c14c4f9c|기록해 둔 놓침을 반영한 사진은 당시 확정 정답으로 대조한다. 빠진 사진이 여전히 없다면 바뀌지 않은 것이다.|
|3|ffd44d6eb6|재평가 대상 선정과 사후 비교에 같은 함수를 쓴다. 포함한 시험 사진과 빠뜨린 사유, 보존한 놓침, 양품, 검사 영역과 읽은 방향, 파일이 맞는 완전한 시험만 쓴다. 처음 화면, 목록, 결과, 보고서에 시험 날짜와 수치를 보인다. 검증 점수 분포는 학습 기록이고 재평가한 사진의 판정으로 검사량을 센다. 재평가로 자동 합격이 열리지 않는다.|
|4|ead52d25bc, 64f03b8662, ab801cd760|이전 평가라는 제목과 날짜를 붙이되 사진 목록을 같은 자리에 유지한다. 두 장을 연달아 고쳐도 보고 있던 목록이 남는다. 재평가 뒤 안내 단추가 사라지고 위에 새 날짜와 시험 수치가 보인다.|
|5|7c91846a10|아직 읽는 동안은 ‘모델 파일 확인 중’으로 표시한다. 확인에 실패하면 알 수 없는 상태로 처리한다.|
|6|88747d7ed1|라인 판정은 화면과 한 평가를 공유하고 그 자리에서 기다리지 않는다. 검증 사진이 없어도 보이는 불량은 불합격으로 보내고 합격 후보만 보류한다.|
|7|54170c8ce4|사진 교체, 삭제, 이름표 수정은 해당 장수를 적는다. 양품, 검사 영역, 읽을 수 없는 기록도 나눴다. 자동 합격을 보류한 까닭과 다시 학습해야 한다는 안내를 붙였다.|
|8|b1fe0c8020, 729ccc1c3a|학습 입력마다 검증·시험에 쓸 부분만 기억한다. 처음에 둔 학습 32개 한도는 마지막 검토에서 사진 40만 장 한도로 바꿨다. 파일 상태가 달라지면 다시 확인한다. 같은 사진과 정답은 한 번만 비교한다. 나중에 재평가한 기록도 이 방법을 쓴다.|
|9|7cf5a02d5d|검출의 작은 집계는 평가를 마치고 발표할 때 쓴다. 이미 측정한 결과를 조회하는 동안에는 학습 기록을 바꾸지 않는다.|

`c6626f85fe`에서 공동 브랜치 `eac8f3d332`를 병합했다. 작업을 마칠 때 프로젝트 사용을 먼저 한 번만 해제하고, 실패했다면 그 근거를 기록한다. 두 모델이 모두 보지 않은 사진을 비교하는 저장소와 입력 선택은 그대로 두었다. `2ffe65ec5`에서 API 형식 두 종류를 다시 생성했다.

`test_evaluation_files_2026_12_25.py:587`는 업데이트만으로 지정 사유를 묻지 않음을 확인한다. `test_crosscheck_explain_merge_2026_12_28.py:694`의 `test_f6_unsuitable_model_designates_without_reason`은 사유가 필요한 부적합 모델이다. 이 시험의 분류 모델도 업데이트를 거치지만, 시험에서 별도로 점수를 바꾼다. 두 기대값 모두 유지했다.

### 두 번째 검토의 재현

수정 전 mvr에서 임시 시험 파일 9건 모두 실패했다. 같은 예를 `test_evaluation_identity_2026_12_29.py`에 옮겼다. 아래는 처음 실행한 이름이다.

- `backend/tests/test_round_two_identity.py::test_name_the_changed_labels`
- `backend/tests/test_round_two_identity.py::test_an_inventory_is_not_a_change`
- `backend/tests/test_round_two_identity.py::test_a_get_of_known_detector_counts_never_edits_the_job`
- `backend/tests/test_round_two_identity.py::test_waiting_for_a_read_is_not_a_change`
- `backend/tests/test_round_two_identity.py::test_new_evaluation_expires_only_when_its_own_inputs_change`
- `backend/tests/test_round_two_identity.py::test_a_page_cannot_occupy_either_line`
- `backend/tests/test_round_two_identity.py::test_new_training_with_a_recorded_miss_is_current[False]`
- `backend/tests/test_round_two_identity.py::test_new_training_with_a_recorded_miss_is_current[True]`
- `backend/tests/test_round_two_identity.py::test_two_label_saves_do_not_parse_the_same_manifest`

- 4번은 실제 서버 mvr `e2e-http/result-correction.spec.ts:79 › 두 장을 연이어 고치고 다시 평가하면 새 시험 수치와 이전 정답을 함께 본다`가 첫 수정 뒤 기존 목록이 없어져 실패했다(0통과, 1실패). 수정 뒤 첫 실행은 1통과, 같은 시험 1실패였다. 과검출이 한 장뿐이라 두 번째 이름표를 바꿀 수 없었다. 시험 자료를 늘려 두 장 이상부터 확인하도록 한 뒤 단독 1건 통과했다.
- 개발 서버 mvr에서 1~3번 관련 18건 통과, 309건 제외. 9번까지 적용하고 새 시험 파일과 보고서·손상된 자료 관련 시험을 함께 실행해 61건 통과, 173건 제외. 공동 브랜치 병합 뒤 저장 시간·목록 측정과 두 프로젝트의 라인 검사, 재평가 후 수정, 지정 사유, 조회 전후 학습 기록 등을 골라 11건 통과, 54건 제외였다.

### 이름표 한 장을 저장한 시간

개발 서버 mvr에서 `bench_label_identity.py`를 사용했다. 설정이 서로 다른 검출 모델들이 같은 검증·시험 사진을 쓴다. 사진 한 장의 박스 폭을 바꾸고 목록의 행과 프로젝트 설정을 저장해 확정하는 구간이다. 사진 파일 쓰기, 네트워크, 학습 시간은 들어가지 않는다. 각 칸은 한 번씩 재고 괄호에 1분·5분·15분 부하를 적었다.

|시점|모델 30개 × 사진 2,000장|모델 10개 × 사진 20,000장|
|---|---|---|
|출발점 069923f06a|0.0279초 (6.63·4.68·4.95)|0.0409초 (6.63·4.68·4.95)|
|입력 파일을 기억한 첫 시도|0.0837초 (18.13·12.08·7.93)|0.2686초 (18.13·12.08·7.93)|
|같은 정답 비교를 한 번으로 줄임|0.0279초 (22.27·17.12·10.61)|0.1086초 (21.53·17.05·10.62)|
|공동 브랜치 병합 뒤 2ffe65ec5|0.0220초 (6.18·12.51·10.72)|0.0591초 (5.93·12.35·10.68)|

위 세 번은 각각 2건 통과했다. 마지막 두 건은 앞의 11건에 들어 있다. 처음에는 2만 장에서 0.228초 더 걸려 목표를 넘었다. 마지막 차이는 각각 −0.006초, +0.018초였다. 같은 마지막 실행에서 사진 2,000장과 모델 30개의 목록 첫 응답은 0.382초(5.57·11.95·10.57)였다. 부하가 달라 속도 개선으로 해석하지 않았다.


### 두 번째 검토 뒤의 화면과 시험

- mvr에서 생성기 3개와 웹 타입 검사 통과, 단위 시험 336개 파일 3,050건 통과, 실패·생략 없음. 린트의 형식 가져오기 4곳은 `e54f91ada0`에서 고쳤다. 가상 서버의 화면 시험 41건 통과, 실패·생략 없음.
- mvr 실제 서버에서 두 번 모두 32건 통과, 1건 실패, 생략 없음. `web/e2e-http/evaluation-charts.spec.ts:273 › 비교 묶음 기록이 없으면 서로 다른 묶음이라고 단정하지 않고 비교를 막는다`의 287행은 ‘선택한 모델에 비교 묶음 기록이 없’을 기다렸다. 병합한 `ff35432244`의 `ModelsPanel.tsx`에서는 ‘다른 묶음에서 하나 더 선택하면 두 모델이 학습하지 않은 사진으로 비교할 수 있습니다.’가 보였다. 다른 담당자의 비교 화면이라 바꾸지 않았다.
- 실제 서버에서 1366×768과 1920×1080으로 두 장을 고치는 동안의 결과, 재평가 직후의 결과, 모델 목록과 첫 화면을 확인했다. 목록에는 시험 66장, 놓침 3장, 재검 29장이 나왔다. 첫 화면에서 작성자와 평가 날짜가 붙어 보이던 곳을 `0d368ab7ac`에서 띄우고 다시 보았다. `c2dbd1e3b4`에서는 교체한 파일로 재평가를 마친 뒤 예상 검사량 화면이 계속 평가를 요구하지 않게 했다.

## 마지막 검토

|순서|커밋|달라진 점|
|---|---|---|
|1|770ae188c3|지금의 합격선, 놓침 목표, 이상 탐지의 합격·불합격 기준과 검사 영역으로 다시 센다. 설정만 바뀌어도 읽을 때 대조한다. 기준이 달라지면 이유를 밝히고 다시 평가하도록 안내한다. 평가 이력에는 당시 기준을 적었다.|
|2|7a657ab8ac, d0cbd535e0|이름표를 고친 뒤에도 학습 당시 검증 사진의 분포와 표를 보고 판정 기준을 바꿀 수 있다. 이 수치가 어느 때의 것인지 카드에 명시했다.|
|3|5e49c23a8d|재평가한 시험의 양품·불량·놓침·과검출·재검 장수로 검사 적합 여부를 판단한다. 합격 보류로 재검한 양품을 모델의 과검출로 세지 않는다. 시험을 다시 해도 검증 사진에서 놓친 불량은 지정 사유로 남긴다.|
|4|83430e8ddc|마스크, 도형과 판독문은 해시로 대조하고 저장하는 동안 같은 값을 한 번만 읽는다. 같은 정답은 한 번만 보관한다. 전체 기록에 걸쳐 40만 행을 넘으면 오래 안 쓴 기록부터 뺀다.|
|5|bcb2b39a94|이름표만 고치면 사진의 판정별 장수는 유지한다. 다시 평가하면 그 시험의 사진별 실제 판정으로 예상 검사량을 센다. 자동 합격은 보류한다.|
|6|f44efc2b53|놓침을 찾는 사진 키를 `missed_evidence.PICTURE_KEYS` 한 곳에 둔다. 시험 사진을 기억할 때도 그 키를 전부 남긴다.|

공동 브랜치 `013931c681`을 `35d7b81744`에서 병합했다. 두 클라이언트의 API 형식은 `79458bfec6`에서 생성했다.

### 바꾸기 전과 바꾼 뒤

아래는 모두 개발 서버 mvr이다. ‘제외’는 고르지 않은 경우다.

- 1번은 수정 전 1건 실패, 49건 제외였다. 수정 뒤 관련 시험 6건 통과, 107건 제외였다.

- `backend/tests/test_evaluation_identity_2026_12_29.py::test_a_new_test_counts_at_the_present_cutoff`

- 2번은 `web/e2e-http/evaluation-charts.spec.ts:466 › 이름표를 고친 뒤에도 재평가 전후에 판정 기준을 저장한다`에서 수정 전 1건 실패, 수정 뒤 두 차례 각각 1건 실패였다. 처음에는 카드가 없었고, 다음에는 시험에서 응답의 종류를 잘못 읽었다. 세 번째는 기준을 두 번 저장한 뒤 이력을 펼치지 않고 찾았다. 고친 뒤 1건 통과했다. 1366×768과 1920×1080에서 카드 원본을 보았다. 학습 당시 수치라는 문구와 검증 불량 8장 중 놓침 1장 경고가 두 곳 모두 읽혔다. 작은 창에서는 그래프가 숫자 아래로 이어졌다.
- 3번은 수정 전 6건 통과, 2건 실패, 107건 제외였다.

- `backend/tests/test_evaluation_identity_2026_12_29.py::test_a_retest_keeps_the_use_card_and_the_validation_warning[False]`
- `backend/tests/test_evaluation_identity_2026_12_29.py::test_a_retest_keeps_the_use_card_and_the_validation_warning[True]`

첫 변경 후 4건 통과, 4건 실패, 107건 제외였다. 합격 보류를 과검출로 세던 부분을 고친 뒤 정리 플러그인을 끄고 8건 통과, 107건 제외였다.

- `backend/tests/test_evaluation_files_2026_12_25.py::test_a_complete_evaluation_of_the_present_files_takes_the_warning_away_and_gives_no_facts[release locks open-none]`
- `backend/tests/test_evaluation_files_2026_12_25.py::test_a_complete_evaluation_of_the_present_files_takes_the_warning_away_and_gives_no_facts[release locks closed-none]`
- `backend/tests/test_evaluation_files_2026_12_25.py::test_a_complete_evaluation_of_the_present_files_takes_the_warning_away_and_gives_no_facts[release locks closed-of other files]`
- `backend/tests/test_evaluation_files_2026_12_25.py::test_a_complete_evaluation_of_the_present_files_takes_the_warning_away_and_gives_no_facts[release locks open-of other files]`

- 4~6번은 `5e49c23a8d`에서 3건 실패, 52건 제외였다. 첫 재현 요청이 대기 중일 때 측정 요청을 올려 앞선 요청을 취소했다. 두 시험이 함께 실행된 일은 없다. 수정 전 코드를 개발 서버의 임시 폴더에 따로 풀어 재현했다. 공동 브랜치 병합 뒤 관련 시험은 6건 통과, 49건 제외였다.

- `backend/tests/test_evaluation_identity_2026_12_29.py::test_forecast_counts_saved_verdicts_after_a_correction_and_a_retest`
- `backend/tests/test_evaluation_identity_2026_12_29.py::test_sixty_trainings_keep_one_copy_of_a_mask_and_read_each_record_once`
- `backend/tests/test_evaluation_identity_2026_12_29.py::test_projection_uses_every_picture_key_of_the_miss_record`

### 이름표 저장과 메모리

개발 서버 mvr에서 앞과 같은 방법으로 검출 모델 60개와 사진 2,000장을 한 번씩 쟀다. `eac8f3d332`에서 0.0180초(부하 4.92·6.40·8.21), 변경 뒤 0.0450초(5.12·5.70·7.69)로 0.0270초 더 걸렸다. 수정 전 시험에서는 같은 60개 기록을 두 번 돌 때 파일을 120회 읽었다. 변경 뒤에는 60회였다.

같은 개발 서버에서 분할 학습 기록 20개에 각각 시험 사진 2만 장과 사진마다 다른 10 KiB 마스크를 넣었다. 기록 간에는 같은 사진과 정답을 사용했다. 파일을 해석한 직후와 같은 사전을 매번 새로 만들어 비교 과정만 `tracemalloc`으로 쟀다. 해석된 원본 한 벌을 포함한 순간 최댓값은 278,957,872바이트, 원본을 놓은 뒤 남은 양은 56,001,614바이트였다(5.12·5.70·7.69). 200 MB 목표와 대조한 값은 비교용으로 남은 양이다. 실제 파일 전체를 읽을 때의 프로세스 메모리는 재지 않았다. 기준 실행은 1건 통과, 3건 제외, 변경 뒤에는 2건 통과, 2건 제외였다.

## 병합 뒤 마지막 확인

대상은 `79458bfec6`이다. 전체 백엔드 묶음과 추가 호스팅은 실행하지 않았다. 앞서 호스팅에서 수집하지 못한 광범위한 검색 결과는 통합 확인으로 남았다. 아래는 개발 서버 mvr이다. 자동 합격 잠금 파일과 두 모델 모두 학습하지 않은 사진의 비교는 바꾸지 않았다.

- `generate_api_types.py`, `generate_web_api_types.py`, `generate_assistant_coverage.py`의 `--check` 3건 모두 일치했다. 웹 타입 검사와 린트 통과, 단위 시험 336개 파일 3,050건 통과, 0건 실패, 0건 생략.
- `web/e2e/`의 `result-fixes`, `orientation`, `explanation`, `result-notices`, `evaluation-charts`, `calibration` 43건 통과, 0건 실패, 0건 생략.
- `web/e2e-http/`의 `result-correction`, `result-fixes`, `training-facts`, `evaluation-charts`, `explanation`, `calibration` 49건 통과, 1건 실패, 0건 생략. 위와 같은 `web/e2e-http/evaluation-charts.spec.ts:273 › 비교 묶음 기록이 없으면 서로 다른 묶음이라고 단정하지 않고 비교를 막는다`의 287행이다. 두 장을 연달아 수정하는 경우와 판정 기준을 두 번 저장하는 경우가 모두 통과했다.
- 백엔드는 위에서 열거한 지정 및 새 시험 5개, 엔진 11개, 공개에서 빠진 시험 22개에 다음 파일 19개를 더했다. 모두 `backend/tests/` 아래에 있다.

`bench_label_identity.py`, `test_a_lost_evaluation_starts_one_job_2026_12_25.py`, `test_evaluation_after_a_move_2026_12_25.py`, `test_no_page_compares_photos_2026_12_25.py`, `test_region_segmentation_copy_2026_12_25.py`, `test_upright_everywhere_2026_12_22.py`, `test_weak_model_no_pass_2026_12_25.py`, `test_unseen_comparison.py`, `test_detector_measurement_2026_12_23.py`, `test_model_bundle_2026_12_22.py`, `test_evaluation_files_2026_12_25.py`, `test_every_page_answers_as_the_doors_2026_12_26.py`, `test_one_checked_reading_2026_12_25.py`, `test_evaluation_orientation_2026_12_22.py`, `test_orientation_check_in_background_2026_12_23.py`, `test_team_assistant.py`, `test_damaged_results_pages_2026_12_25.py`, `test_certifying_cohort_2026_12_22.py`, `test_v2_evaluation_charts.py`.

공동 실행에서 같은 범위를 확인 중이어서 담당자의 요청으로 위 57개 파일 실행을 중단했다. 내 pytest에만 중단 신호를 보냈다. 중단 시점 mvr은 1,110건 통과, 15건 실패, 6건 생략, 예상된 실패 16건, 준비 오류 4건이었다. 생략은 외부 제공자 실시간 시험 1건, 승인된 학습 파일이 필요한 경우 3건, GPU 분할 1건, 별도 회전 박스 실행 환경 1건이다. 이 실행은 완료된 검증으로 세지 않는다. 아래 첫 15건이 실패, 마지막 4건이 준비 오류다.

- `backend/tests/test_a_lost_evaluation_starts_one_job_2026_12_25.py::test_the_figures_of_a_stopped_model_are_called_earlier_ones_only_when_they_are[False]`
- `backend/tests/test_a_lost_evaluation_starts_one_job_2026_12_25.py::test_the_figures_of_a_stopped_model_are_called_earlier_ones_only_when_they_are[True]`
- `backend/tests/test_orientation_check_in_background_2026_12_23.py::test_the_assistant_gets_no_figure_of_an_evaluation_that_does_not_stand[True]`
- `backend/tests/test_orientation_check_in_background_2026_12_23.py::test_a_start_and_an_opening_answer_while_the_photos_are_still_read`
- `backend/tests/test_orientation_check_in_background_2026_12_23.py::test_the_assistant_gets_no_figure_of_an_evaluation_that_does_not_stand[False]`
- `backend/tests/test_orientation_check_in_background_2026_12_23.py::test_report_keeps_a_split_change_visible_while_orientation_is_open`
- `backend/tests/test_orientation_check_in_background_2026_12_23.py::test_the_report_of_a_model_that_is_not_checked_says_that`
- `backend/tests/test_orientation_check_in_background_2026_12_23.py::test_reference_waits_for_the_same_models_check`
- `backend/tests/test_orientation_check_in_background_2026_12_23.py::test_the_report_gives_the_training_as_the_reason[evaluation0]`
- `backend/tests/test_orientation_check_in_background_2026_12_23.py::test_the_model_list_has_only_figures_that_stand[evaluation1]`
- `backend/tests/test_orientation_check_in_background_2026_12_23.py::test_the_model_list_has_only_figures_that_stand[evaluation0]`
- `backend/tests/test_v2_evaluation_charts.py::test_classification_pre_hold_counts_are_shared_across_surfaces`
- `backend/tests/test_good_label_readers_2026_12_24.py::test_every_reader_of_the_good_label_has_an_answer_for_a_missed_defect`
- `backend/tests/test_every_page_answers_as_the_doors_2026_12_26.py::test_the_good_answers_of_a_model_with_another_record_are_held_and_its_rejects_stay[no record]`
- `backend/tests/test_every_page_answers_as_the_doors_2026_12_26.py::test_the_good_answers_of_a_model_with_another_record_are_held_and_its_rejects_stay[another class]`
- `backend/tests/test_orientation_check_in_background_2026_12_23.py::test_the_designation_preview_names_the_training_beside_figures_that_stand`
- `backend/tests/test_orientation_check_in_background_2026_12_23.py::test_the_forecast_names_the_training_and_asks_for_no_more_defects`
- `backend/tests/test_orientation_check_in_background_2026_12_23.py::test_the_preview_names_the_training_of_the_current_model_too`
- `backend/tests/test_orientation_check_in_background_2026_12_23.py::test_the_assistant_gets_figures_that_stand_and_the_reason_of_the_hold`

이 중 방향 확인 시험은 입력 기록을 읽을 수 없다는 안내가 먼저 나왔고, 차트의 검증 장수를 대조한 시험은 목록의 `missed`가 없었다. 마지막 요청에 따라 이 두 파일은 공동 브랜치에서 확인하도록 남겼다. 아래 보완 뒤 넓은 범위를 다시 실행하지 않았다.

## 공동 실행에서 확인한 보완

1. `45003751ba`에서 모델이 배운 양품이 다르거나 합격선이 없으면 양품이라고 부른 불량을 모두 놓친 것으로 센다. 합격을 보류하려고 둔 값 1은 평가 이력에 표시하지 않는다. 합격선 항목은 있으나 값이 없는 경우도 시험에 넣었다.
2. `6743f0832d`에서 사진 이름표, 박스, 분할 영역의 이름, 양품을 비교할 때 `store.label_key`를 쓴다. 저장 당시와 지금의 한글이 같은데 조합 방식만 다르면 다시 평가할 필요가 없다. 원래 표기를 유지하는 백업 대조는 통합 담당자가 맡는다.
3. `181937383c`에서 회전 박스 모델은 새 불량이 들어와도 자동 합격을 지원하지 않는다는 사유를 먼저 알린다. 새로 학습해도 열리지 않는 합격을 약속하지 않는다.
4. `4cb6bb2ede`에서 지정 사유 시험은 새 시험에서 놓친 두 장과 다른 파일의 수치를 보여 주지 않는지 확인한다. 현장 근거·예상 검사량 시험에 프로젝트 위치, 모델 기록, 사진의 확정된 이름표 목록과 학습한 종류를 넣었다. 양품을 묻는 곳 중 `compare_later`는 놓침 기록을 반영한 시험 사진을 대조하고, `_read_cohort`는 이미 기록된 평가의 양품 이름을 읽는다.
5. `f7c2c4f37f`에서 지정 창에 후보 수치가 없으면 지정 거절 문구에도 ‘표시한 평가’라는 말이 나오지 않게 했다.
6. `d730ec9f10`에서 학습 중 사진을 교체하고 하나를 지우면 다시 색인한 뒤 두 사진의 이전 번호가 없어진다고 확인한다. 원래의 수치는 그대로 대조한다. 양품을 구분하지 않던 모델에 양품을 정하면 3장이라는 시험 규모만 남고 현재 수치는 없다는 것이 이번 규칙이다. 재평가 대역에도 모델 파일을 넣었다.

공동 실행에서 맡기로 한 항목은 이 브랜치에 반영하지 않았다. 비교 화면의 안내, 바쁜 때 파일을 다시 여는 시험, 이름표 수정 요청과 놓침 기록의 시험 대역, 백업에서 이름표 표기를 대조하는 방법, 다음 학습에만 적용되는 재검 목표, 이력의 단위 표시, 현장 집계의 정책 문구가 이에 해당한다.

### 인계 직전 실행

마지막 코드 `d730ec9f10`에서 요청받은 아래 8개 파일 전체를 개발 서버 mvr에서 실행했다. **293건 통과, 실패·생략·오류·예상된 실패 모두 0건**이다.

- `test_a_lost_evaluation_starts_one_job_2026_12_25.py`
- `test_v2_model_manifests.py`
- `test_evaluation_identity_2026_12_29.py`
- `test_evaluation_files_2026_12_25.py`
- `test_designation_reasons_2026_12_25.py`
- `test_day_one_routing.py`
- `test_field_evidence.py`
- `test_good_label_readers_2026_12_24.py`

요청이 바뀌기 전의 넓은 실행에서 실패한 두 양품 조건과 한글 조합에 관한 별도 파일은 이 8개에 들어 있지 않다. 새 시험 파일에서 합격선이 없는 모델, 한글 이름의 조합이 다른 정답과 영역, 표기가 바뀌기 전의 재평가, 새 불량이 있는 회전 박스를 확인했다. 마지막 보완은 백엔드에만 적용했으며 이때 웹과 생성기는 다시 실행하지 않았다.

개발 서버에서 이 작업 폴더를 쓰는 프로세스를 확인했다. 중단한 시험이 띄운 학습 작업과 나머지 시험·브라우저·서버는 모두 종료되어 확인용 셸만 남았다. `mvr --drop`으로 서버의 작업 폴더와 임시 파일을 정리했다. 화면 캡처는 커밋하지 않았다.
