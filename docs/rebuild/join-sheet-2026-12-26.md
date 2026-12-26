# 첫날 안내와 품목 평가표 통합 기록 · 2026-12-26

기준은 `94a58eb25`이다. `330018d93`을 먼저 병합하고(`860eabdfe`), 양품 답변의 설정 번호를 맞췄다(`43802eeca`). 다음에 `35a9233fe`을 병합했다(`689bcfb50`). 이후 관리·백업 통합본 `b4fd1cb29`을 `3b434b11e`로, 학습 회차 통합본 `6f9a1c750`을 `b757007b7`로 병합했다. 문서를 쓰기 전 마지막 커밋은 `a9335de0b`이다. 평가표에 들어 있던 첫날 안내는 `cbde75769`까지의 8개 변경이었다. 물음, 시간 추정, 첫 안내, 학습 시작 줄은 첫날 안내의 최종본을 유지했다. 첫날 안내 병합 때 8개 파일에서 충돌했다. 그 결과에 평가표를 병합할 때는 15개 파일에서 충돌했다.

## 충돌을 푼 방법

|파일|결정|
|---|---|
|`photo_pages.py`|기존 `first=False`, 사라진 양품 지정 종료, 요청 정리(`settle`), 이름표 순서를 유지했다. `_label_names`와 `_stamp_labels`를 추가했다. 이름표와 양품의 변경이 모두 끝난 뒤 같은 트랜잭션에서 번호를 매긴다. `append`의 호출도 남겼다.|
|`routes.py`|기존 양품과 변경 이력에 필요한 값을 보존하고, 답변에는 화면에서 읽은 설정 번호를 요구한다.|
|`test_api_v2_audit_contract.py`, `test_crosscheck_verdict.py`, `test_day_one_routing.py`|사진을 열어 보는 준비와 `save_good_label` 등 양쪽에서 쓰는 함수를 모두 가져온다.|
|`journey.spec.ts`, `training-curves.spec.ts`|물음과 추정 결과를 기다리는 절차, 진행 중인 학습을 더 기다리는 절차, 긴 제한 시간, 결과 주소 확인을 함께 살렸다. 이상 탐지용 인터프리터에서 `import anomalib`를 확인하는 부분도 남겼다. 평가표 병합에서는 첫날 안내의 최종 흐름을 유지했다.|
|`__init__.py`, `access.py`|기존 경로에 평가표 경로를 더했다. 문서 접근 검사 목록에는 `create_evaluation_sheet_report`를 추가했다. 두 사람이 확인하는 영역의 동작은 그대로 뒀다.|
|`inspection.py`, `line_inference.py`|폴더 검사에서 `unstarted.stored` 뒤에 `keep`을 실행한다. 라인에서는 기록이 확정된 다음 첫 반환 전에 시운전이 아닌 사진을 넘긴다. 합격을 내보내기 직전의 검사 전체를 유지했다.|
|`operation_trends.py`, `report_cover.py`, `routing_forecast.py`|기존 보류·출력 경로와 재검 집계, 평가표 및 자동 합격 진행 상황에 필요한 이름을 함께 가져온다.|
|`test_acceptance_object_ids.py`, `test_one_verdict_at_every_exit.py`|이름표 요청과 평가표를 모두 시험한다. `leaving.Moment`와 평가표가 읽는 기록을 모두 출구 목록에 남겼다.|
|`docs/manual/README.md`, `OperationOverview.tsx`, `OperationScreen.tsx`|기존 사용 설명서 목록과 운영 현황의 안내 및 이동 경로를 남기고 평가표 항목을 연결했다.|
|`web/src/api/generated.ts`, `src/renderer/services/generated/apiTypes.ts`, `docs/rebuild/assistant-coverage.md`|첫 병합에서 웹 형식, 둘째 병합에서 세 파일에 충돌이 났다. 두 번 모두 개발 서버에서 세 생성기를 실행해 결과를 가져왔다.|

관리·백업 통합본의 충돌은 네 파일이었다. `docs/manual/README.md`와 `web/src/messages.help.ts` 모두 19번을 `windows-clients.md`, 20번을 `evaluation-sheet.md`로 맞췄다. 첫 화면을 포함한 21쪽의 순서와 제목을 `help-report.spec.ts`에서 확인한다(`8714fbd4e`). `apiTypes.ts`와 `assistant-coverage.md`는 다시 생성했다. 통합 후 도우미 적용 범위는 전체 323개 중 도구 182개다.

학습 회차 통합본에서 충돌한 18개 파일은 다음과 같이 합쳤다.

|파일|결정|
|---|---|
|`report_cover.py`, `report_tables.py`, `routing_forecast.py`, `checks.test.ts`|재검 집계, 자동 합격 진행, 저장 값 판독, 합격을 열지 못하는 이유와 조치, 이름표 질문과 사진 수 검사를 함께 남겼다.|
|`routes.py`|파일 없이 시작하는 회차와 장치 종류를 예상 시간과 학습 기록 양쪽에 반영했다. 장치 판독 함수, 엔진 문제 우선 안내, 검사 종류별 운영 지정 제한, `fromNothing`과 `singleReason`을 유지했다.|
|`test_assistant_product_journeys.py`, `test_model_identity_after_a_move_2026_12_24.py`, `test_patch_classification.py`|학습할 수 있는 사진 묶음과 번호를 붙인 양품 답변을 함께 쓴다.|
|`test_automatic_training.py`|두 가지 준비 함수와 `EVERY_CANDIDATE`를 남겼다. 시험 몫이 없는지에 따라 선택에 쓴 자료를 확인하고, 요청 상한과 실제 학습한 수를 구분해 예상 시간을 대조한다.|
|`journey.spec.ts`, `site-helpers.ts`, `training-curves.spec.ts`, `training.spec.ts`|양품 답변과 강도 선택을 함께 넣었다. 비교할 때만 전체 예상 응답을 기다린다. 학습용 사진과 후보 이름은 회차 쪽을 따르고, 양쪽 대기 절차와 긴 제한 시간, 결과 주소 확인을 남겼다.|
|`training.ts`, `TrainScreen.tsx`, `TrainingNotices.tsx`, `train.css`|시작 확인란은 시작 단추 옆에 한 번만 둔다. 낮은 창의 요약과 간격, 사전 학습 파일이 없는 검출 안내, 처음부터 학습하는 회차, 기본 모델만 가능한 이유와 다시 학습할 때의 안내를 함께 둔다.|
|`RoutingForecast.tsx`|진행 표와 근거 부족을 구분하고, 사진을 늘려도 합격하지 못하는 사유에는 부족한 수를 내지 않는다.|

## 함께 쓸 때 달라진 부분과 시험

- 폴더를 다시 읽어 마지막 양품 사진이 다른 이름표로 가면 기존 양품 지정을 끝낸다. 그 전에 읽은 번호로 답하면 409를 받고 상태가 그대로다. 새 번호로만 지정할 수 있다(`test_an_answer_from_before_a_folder_reread_cannot_replace_the_missing_good_label`). 쓰기 자체가 거절되면 두 번호 모두 이전 값이다(`test_the_number_is_never_lowered_by_an_older_copy`).
- 갱신 후 양품 지정이 필요한 경우와 폴더를 다시 읽어 지정이 끝난 경우 모두 시작 목록과 학습에서 같은 문제를 알린다. 사진과 이름표의 기존 선택란 한 곳에서만 답한다. 새 프로젝트의 ‘종류만 분류’ 물음은 여기에 함께 나타나지 않는다. 첫날 브라우저 시험에서 두 경로 모두 답변의 `If-Match`를 확인한다. 두 화면을 대조하다가 시작 목록 왼쪽에서 양품 지정을 안내하면서 오른쪽에서는 검사를 시작하라고 하는 경우를 발견했다. `39ced626c`에서 이런 행은 관리와 운영이 가능한 사람이 누르면 학습과 같은 선택란으로 연결했다. 다른 역할은 결과를 열고 진행 중인 재검으로 가는 길은 그대로다. 단위 시험은 단일 설치와 여섯 역할을 보고, 실제 서버 시험은 목록의 행을 눌러 선택란이 하나인지 확인한다. 열두 장을 옮긴 뒤에는 되돌리기와 양품 질문을 두 줄로 놓고, 실제로 되돌린 뒤 양품 지정이 비어 있는지도 확인한다.
- 라인 요청에 파일 읽기나 판독기 시작 잠금을 두지 않았다. 서비스 시작 때 판독 스레드를 한 번 준비한다. 대기 중인 사진이 16장이면 다음 사진을 건너뛴다. 판독기를 막은 채 응답과 초과 사진 생략을 확인한다(`test_a_line_answer_does_not_wait_for_the_pixels`). 폴더 검사는 별도 화소 파일의 잠금을 기다리지 않는다. 파일을 잠그거나 디스크 가득 참을 흉내 내도 검사는 끝나며 그 저장소에는 화소가 없다(`test_the_pixel_store_can_skip_a_photo_without_stopping_inspection[busy/full]`). 나중에 원본을 찾으면 다시 대조할 수 있다. 라인 원본은 공통 함수 `which_kept`와 `kept_photo`를 거쳐 장부 안팎을 모두 읽는다(`test_a_line_photo_kept_by_its_own_record_is_read_as_the_line_keeps_it`).
- `_read_one`과 다른 모델의 `_link`는 저장된 표본 배정이 있으면 `assigned`와 `complete`로 확인한다. 망가진 배정은 사진 이름을 적고 평가표를 보류한다. 키나 설정이 없는 경우와 다른 모델의 깨진 연결을 시험했다(`test_a_sample_assignment_nobody_can_interpret_is_not_a_missing_one`, `test_unreadable_links_of_another_model_hold_the_sheet_by_name`). 정상 사례에는 실제 배정 함수를 썼다. 진행 표도 같은 표본 판독과 `word`를 써서 망가진 설정을 빼고 나머지 부품을 센다(`test_an_unreadable_sample_is_not_a_confirmed_part`).
- 평가표는 검사 기록에 `legible`, 현재 판정에 `pass_held`, `show_verdict`와 공통 보류 사유를 쓴다. 라인 이력은 라인의 판정 함수를 거친다. 사람의 의견과 표본의 근거는 `opinions`, `field_evidence.word`를 따른다. 보류된 사진으로 유리한 수를 늘릴 수 없고 놓친 결함은 남는다. 부품을 입증하지 못한 촬영(`test_unproven_line_capture_cannot_add_a_good_photo`), 다른 모델이 같은 사진에서 받은 불합격(`test_a_reject_of_the_same_picture_stops_a_good_even_from_another_model`), 양품 지정이 끝난 뒤의 모델 합격(`test_an_ended_good_role_never_offers_a_sheet_on_the_old_basis`)을 나눠 시험했다. ‘확인 대기’는 현재 판정인 `now`로 센다(S335).
- 날짜는 `yyyy-mm-dd`로 입력하고 실제 달력에 없는 날은 설명과 함께 거절한다. 확률은 운영 기준 편집 화면과 같은 백분율로 보이며 이상 점수는 원래 단위를 쓴다. 평가 근거는 처음에 접고, 화면 너비는 다른 운영 화면에 맞췄다. 화면에 보이는 12자리 값은 판정 기준의 버전이므로 기준 설명 끝으로 옮겼다. 개별 사진을 나열하는 표는 HTML과 엑셀에 있어 그 표의 첫 열을 사진 이름으로 바꿨다. 날짜와 기준 표시 단위 시험, 평가표 브라우저 시험, `test_missed_photos_and_missed_records_are_two_figures`에서 확인한다(S27, S11).

- 학습할 후보를 정하는 `automatic_training.plan`과 각 후보의 속도, 고급 설정, 검증만 할지를 정하는 `run_settings`를 예상 시간과 실제 학습 양쪽에서 쓴다(`c55501ada`). 첫 모델은 한 단추로 학습하는 기본 모델이다. 뒤의 후보에는 약속한 모델과 사전 학습 여부가 들어간다. 빠른 분류 파일만 있으면 2개를 요청해도 1개 시간만 보인다. 정밀형만 있으면 이 모델을 선택한다. 두 모델을 실제로 비교할 때는 둘의 시간이 있어야 합산한다(`test_the_whole_time_needs_a_record_of_every_candidate_that_would_run` 두 경우). 처음부터 학습하거나 기본 모델 하나만 가능한 화면은 강도를 묻지 않고 후보 합계도 요청하지 않는다(`training-facts.spec.ts`). 빠르게는 단일 시간, 그 밖의 비교는 합계만 표시한다.
- `review_counts`는 이미 읽은 판정과 예측 결과를 센다. `pass_progress`는 현재 적용한 설정과 근거, 표본 배정을 읽는다. 두 파일에서 `stored_values`가 다루는 저장된 검사 방침·합격 규칙·검사 명세·사유 목록을 직접 풀어 읽는 곳은 찾지 못했다. 학습 회차 병합에서는 두 파일을 바꾸지 않았다.

### 설정 번호를 함께 보내도록 바꾼 시험

원래 확인하던 결과를 그대로 두고 시험 준비에서 `save_good_label`을 썼다. 번호가 없거나 오래된 답변 자체를 시험할 때는 해당 요청을 그대로 보냈다.

첫날 작업에서 바꾼 15개와 통합 중 추가로 바꾼 11개를 모두 적었다. 파일명은 `backend/tests` 아래의 경로다.

- 통합 중 추가한 파일 — `test_a_good_role_without_its_label_ends_2026_12_26.py`, `test_a_name_that_looks_like_the_good_label_2026_12_26.py`, `test_crosscheck_evalsheet_2026_12_22.py`, `test_crosscheck_join_2026_12_23.py`, `test_evaluation_proves_its_photos_2026_12_25.py`, `test_every_page_answers_as_the_doors_2026_12_26.py`, `test_model_identity_after_a_move_2026_12_24.py`, `test_model_without_the_good_class_2026_12_26.py`, `test_only_the_learned_good_class_passes_2026_12_26.py`, `test_photo_hold_gap_2026_12_22.py`, `test_unreadable_action_2026_12_25.py`
- 먼저 바꾼 파일 — `test_api_v2.py`, `test_api_v2_audit_contract.py`, `test_assistant_photo_edits.py`, `test_assistant_product_journeys.py`, `test_crosscheck_explain_2026_12_20.py`, `test_crosscheck_verdict.py`, `test_day_one_calibration.py`, `test_day_one_routing.py`, `test_normal_label_revision.py`, `test_normal_label_upgrade.py`, `test_operating_model.py`, `test_patch_classification.py`, `test_v2_enhancement.py`, `test_v2_explanations.py`, `test_v2_synthetic_defects.py`
- 학습 회차 통합 때 `5b5b41ba3`에서 5개 파일의 6곳을 더 바꿨다. `test_automatic_training.py`, `test_candidate_before_its_answer.py`(두 곳), `test_day_one_routing.py`(위와 같은 파일), `test_reason_of_the_photo.py`, `test_search_the_server_chooses.py`다.

## 저장과 백업

- 프로젝트 안의 `v2/photo-pixels.sqlite`에는 `photos(digest, file, shown)`, `unopened(digest)`가 생긴다. 원본이 남지 않은 사진의 화소 대조 값은 복구할 수 없다.
- `v2/evaluation-sheets/<id>.json`은 작성 당시의 평가표와 사진 근거를 보관한다. 목록과 대조 값은 프로젝트 상태 `evaluationSheets`에 있다. 프로젝트 상태에 `reviewCapacity`, `reviewCapacityAt`, `criterionEvents`, `unnumberedParts`, `restoreConfirmations`, `labelRevision`, `normalLabelCleared`도 확인한다.
- 프로젝트 공용 폴더의 `.v2-training-times.sqlite`는 `durations(job, project, basis, seconds)`와 `duration_basis` 색인으로 기존 작업 시간을 찾는다. 개별 프로젝트의 판정 근거와 용도가 다르다.

`d2f53d042`에서 `team_contents.V2`에 평가표 폴더와 화소 파일을 추가했다. 시간 기록은 이미 `PROJECTS`와 `PROJECT`에 있다. `test_restore_reopens_the_stored_sheet_with_the_same_digest_and_pixel_evidence`는 평가표를 보관한 프로젝트를 백업해 새 폴더에 복원하고, 표를 다시 열어 번호와 사진 수, JSON 파일의 SHA-256, 화소 대조 기록을 비교한다.

## 양쪽이 바꿨고 자동 병합된 파일

아래는 두 부모와 공통 기준, 병합 결과를 파일 끝까지 읽어 추가·누락된 줄을 대조한 목록이다. 전체 대조는 스크립트로 했고 바뀐 부분과 이어지는 호출부를 따로 읽었다. 모든 줄을 눈으로 검토했다는 뜻은 아니다. 생성물은 생성 결과로 확인했다.

### 첫날 안내 병합 · 54개

```text
backend/api/v2/approval_revision.py
backend/api/v2/response_models.py
backend/api/v2/search_jobs.py
backend/api/v2/training_preparation.py
backend/tests/test_api_v2.py
backend/tests/test_assistant_photo_edits.py
backend/tests/test_assistant_product_journeys.py
backend/tests/test_crosscheck_paths.py
backend/tests/test_day_one_calibration.py
backend/tests/test_drift_watch.py
backend/tests/test_operating_model.py
docs/deploy.md
docs/manual/administrator.md
docs/manual/quality.md
docs/rebuild/api-v2.md
src/renderer/services/generated/apiTypes.ts
web/e2e-http/apply.spec.ts
web/e2e-http/data-readiness.spec.ts
web/e2e-http/evaluation_charts_fixture.py
web/e2e-http/evaluation_fixture.py
web/e2e-http/oriented.spec.ts
web/e2e-http/photo-work.spec.ts
web/e2e-http/region.spec.ts
web/e2e-http/site-helpers.ts
web/e2e-http/training.spec.ts
web/e2e-team/rehearsal.spec.ts
web/e2e/data-ux.spec.ts
web/e2e/review-steady.spec.ts
web/e2e/training-state.spec.ts
web/src/api/fake/index.ts
web/src/api/hooks.ts
web/src/api/http/adapter.test.ts
web/src/api/http/evaluationHttp.test.ts
web/src/api/http/index.ts
web/src/api/http/mapping.ts
web/src/api/training.ts
web/src/api/types.ts
web/src/components/TrainingNotices.tsx
web/src/domain/nextStep.test.ts
web/src/domain/nextStep.ts
web/src/domain/thresholdPreview.ts
web/src/messages.evalcharts.ts
web/src/messages.help.ts
web/src/messages.ts
web/src/screens/StartScreen.tsx
web/src/screens/TrainScreen.tsx
web/src/screens/data/ClassificationBoard.tsx
web/src/screens/data/DataScreen.tsx
web/src/screens/data/SegmentationEditor.tsx
web/src/screens/help/manual.test.ts
web/src/screens/operation/OperationOverview.tsx
web/src/screens/result/ModelNote.tsx
web/src/screens/result/ReviewView.tsx
web/src/screens/result/ThresholdPreview.tsx
```

### 평가표 병합 · 23개

```text
backend/api/v2/report_tables.py
backend/api/v2/reports.py
backend/api/v2/routes.py
backend/api/v2/store.py
backend/tests/test_api_v2_report_cover.py
backend/tests/test_api_v2_reports.py
backend/tests/test_crosscheck_join_2026_12_23.py
docs/manual/administrator.md
docs/manual/auto-pass.md
docs/manual/glossary.md
web/e2e-http/calibration.spec.ts
web/e2e-http/open_gate_fixture.py
web/src/api/fake/lifecycle.ts
web/src/api/http/index.ts
web/src/api/types.ts
web/src/manualPhrases.test.ts
web/src/messages.help.ts
web/src/messages.ts
web/src/screens/help/FirstGuide.tsx
web/src/screens/help/manual.ts
web/src/screens/result/PassEvidence.tsx
web/src/screens/result/RoutingForecast.tsx
web/src/screens/result/ThresholdPreview.tsx
```

### 관리와 백업 병합 · 19개

```text
backend/api/v2/__init__.py
backend/api/v2/access.py
backend/api/v2/inspection.py
backend/main.py
backend/tests/test_api_v2.py
docs/deploy.md
docs/manual/administrator.md
docs/manual/auto-pass.md
docs/manual/glossary.md
docs/manual/quality.md
docs/rebuild/api-v2.md
web/e2e-http/journey.spec.ts
web/e2e-http/region.spec.ts
web/src/api/generated.ts
web/src/manualPhrases.test.ts
web/src/messages.operation.ts
web/src/messages.ts
web/src/screens/help/manual.test.ts
web/src/screens/help/manual.ts
```

### 학습 회차 병합 · 32개

```text
backend/api/v2/inspection.py
backend/api/v2/line_inference.py
backend/api/v2/response_models.py
backend/api/v2/search_jobs.py
backend/api/v2/training_preparation.py
backend/tests/test_api_v2_audit_contract.py
backend/tests/test_api_v2_report_cover.py
backend/tests/test_automatic_training_restart.py
backend/tests/test_crosscheck_paths.py
backend/tests/test_day_one_routing.py
backend/tests/test_v2_enhancement.py
docs/deploy.md
docs/manual/auto-pass.md
docs/manual/glossary.md
docs/manual/quality.md
docs/manual/reports.md
src/renderer/services/generated/apiTypes.ts
web/e2e/training-state.spec.ts
web/src/api/fake/index.ts
web/src/api/generated.ts
web/src/api/http/index.ts
web/src/api/types.ts
web/src/domain/checks.ts
web/src/domain/nextStep.test.ts
web/src/domain/nextStep.ts
web/src/domain/training.test.ts
web/src/messages.trainingState.ts
web/src/messages.ts
web/src/screens/result/PassEvidence.tsx
web/src/screens/result/ReviewView.tsx
web/src/screens/train/AdvancedScreen.tsx
web/src/screens/train/StartChecks.tsx
```

## 실행 결과

개발 서버에서 `mvr`로 한 번에 한 묶음씩 실행했다. 첫 묶음은 한 프로세스, 두 번째는 파일을 나눠 네 프로세스로 실행했다. 개발 반복용 `MV_TEST_ONE_API_DESCRIPTION=1`을 쓴 묶음에서는 같은 프로세스의 API 설명을 재사용한다. 재실행한 항목이 있어 아래 숫자는 합산하지 않는다.

|실행|통과|건너뜀|예상 실패|실패|
|---|---:|---:|---:|---:|
|mvr 첫 병합 뒤 34개 파일|1,107|1|24|1|
|mvr 첫 실패 단독, 정리 플러그인 끔|0|0|0|1|
|mvr 둘째 병합 뒤 15개 파일|820|0|43|4|
|mvr 위 두 묶음의 실패 5건, 정리 플러그인 끔|1|0|0|4|
|mvr 표본 키와 임계값 수정 후, 정리 플러그인 끔|26|0|0|0|
|mvr 학습 회차 병합 뒤 후보 시간·복원·백업 목록·처음부터 학습 선별|43|0|0|0|
|mvr 학습 회차 병합 뒤 30개 파일|1,094|0|11|3|
|mvr 마지막 묶음의 실패 3건, 정리 플러그인 끔|2|0|0|1|
|mvr 예제 회차 수정 후 위 3건과 시간·사전 점검 시험|8|0|0|1|
|mvr 사전 점검 2건, 정리 플러그인 끔|1|0|0|1|
|mvr 파일 유무 설정을 고친 뒤 사전 점검과 예제 시간|3|0|0|0|
|mvr 공개 검사에서 제외된 10개 파일|29|0|3|0|

첫 묶음의 실패는 다음 사례다.

```text
backend/tests/test_api_v2.py::test_recorded_normal_label_drives_pass_fail_and_review
```

양품의 옛 이름을 불량 이름표로 재사용하면 변경을 허용하고 그 이름의 양품 자격을 끝내는 결정과, 기존 시험이 요구한 409가 충돌했다. 플러그인을 꺼도 200이었다. 지시에 따라 앞 작업의 `23c9d564c`를 그대로 가져와 `7cbe417bb`로 반영했다. 다음 재검사에서 통과했다.

둘째 묶음에서 실패하고 플러그인을 꺼도 같았던 네 사례다.

```text
backend/tests/test_evaluation_sheet_basis.py::test_a_sample_assignment_nobody_can_interpret_is_not_a_missing_one[key-no-text-NG]
backend/tests/test_evaluation_sheet_basis.py::test_a_sample_assignment_nobody_can_interpret_is_not_a_missing_one[key-no-text-OK]
backend/tests/test_crosscheck_evalsheet_2026_12_22.py::test_newly_passed_known_defect
backend/tests/test_evaluation_sheets.py::test_an_earlier_miss_holds_while_the_threshold_in_force_still_passes_it[0.99-False]
```

- 표본 키가 목록이면 캐시에 들어가기 전에 예외가 나서 새 판정을 저장할 수 없었다. `47b0cc0b2`에서 글자가 아닌 키는 기존의 이름 없는 배정 경로로 보내고 객체인 경우도 추가했다.
- 판정 기준을 다시 적용할 때 옛 함수 `would_pass`가 없어 재판정을 할 수 없었다. 현재 기준에서 새로 합격할 불량 한 건을 놓쳐 확대 가능으로 보이기도 하고 이미 합격하지 않는 불량 때문에 계속 보류하기도 했다. `91a01d509`에서 폴더 검사와 라인이 쓰는 `field_evidence.model_answer`를 호출하고 기준과 같은 값, 바로 아래 값도 확인했다.

마지막 묶음에서 실패한 세 사례와 추가로 확인한 사전 점검 한 사례는 다음과 같다.

```text
backend/tests/test_automatic_training.py::test_budget_from_training_endpoint[few photos and no test photos]
backend/tests/test_rollback_set_aside_2026_12_22.py::test_a_backup_that_is_cut_starts_the_service_again[INT]
backend/tests/test_restore_ends_carried_passes_2026_12_23.py::test_the_first_start_after_a_restore_ends_the_passes_an_earlier_version_carried[earlier]
backend/tests/test_api_v2_audit_contract.py::test_training_preview_and_estimate_never_submit[False]
```

- 자동 학습 예제의 두 번째 후보는 예제 전용 60회와 한 묶음 4장으로 학습했지만, 시간 조회에서는 보통 설정을 썼다. 정리 플러그인을 꺼도 합계가 비었다. `52e25041b`에서 시작할 때와 같은 `sample_recipe.settings`를 거치게 했다. 실제 학습의 합계와 `test_automatic_sample_time_uses_the_same_rounds_as_training`이 통과했다.
- 백업 중단은 30초 안에 끝나지 않았고, 복원 시험에서는 백업하는 사이에 `line-originals/index.sqlite-journal`이 바뀌었다. 두 건 모두 정리 플러그인을 끄고 재실행했을 때와 다시 켜고 재실행했을 때 통과했다. 원인은 확정하지 못했다. 두 시험과 백업 중단·복원 동작은 바꾸지 않았다.
- 사전 점검에서 분류 기본형 파일이 없을 때 정밀형 파일까지 없는 것으로 가정했다. 플러그인을 꺼도 실패했다. `a9335de0b`에서 두 파일의 유무를 함께 설정했다. 기대한 답변은 유지했다.
- 마지막 30개 파일에서 예상 실패 11건은 모두 `test_evidence_outlook.py`에 있었다. 이번 통합에서 엄격한 예상 실패 표시는 바꾸지 않았다.

`mvg web` 51909618637은 단위 시험 280개 파일 2,602건 통과, 건너뜀과 실패 0건이었다. 다만 `mapping.ts`에서 `normalLabelRequired`의 빈 값을 처리하지 못한 형식 오류로 형식 검사, 단위 시험 단계와 빌드가 실패했다. `5a3111d2d`에서 수정한 뒤 51909990974는 형식 검사, 린트, 단위 시험(280개 파일 2,602건 통과, 건너뜀과 실패 0건), 빌드가 모두 성공했다.

### 관리·백업과 학습 회차를 합치기 전에 한 화면 검사

`mvr`에서 실제 서버로 `first-day.spec.ts`, `evaluation-sheet.spec.ts`와 촬영용 임시 시험 한 건을 실행했다. 16건 통과, 1건 건너뜀, 5건 실패였다. 실패한 제목은 아래와 같다.

- `e2e-http/evaluation-sheet.spec.ts` · 재검 한도를 정한 뒤에만 확대 가능이 되고, 만든 평가표는 뒤의 판정으로 바뀌지 않는다
- `e2e-http/first-day.spec.ts` · 첫 모델의 결과에서 바로 시작한 폴더 검사는 비운영 검사이고 합격 후보를 모두 재검으로 둔다
- `e2e-http/first-day.spec.ts` · 알릴 한계가 하나도 없을 때만 저장된 판정 기준을 한 줄로 접는다
- `e2e-http/first-day.spec.ts` · 묻는 사이 다른 사람이 이름표를 맞바꾸면 답을 저장하지 않고 지금의 이름표로 다시 묻는다
- `e2e-http/first-day.spec.ts` · 양품 지정이 끝난 프로젝트는 학습에서 한 곳으로 안내하고 화면에서 본 설정 번호로만 저장한다

평가 근거를 펼치고 검사할 폴더를 명시했다. 저장한 기준 74.01%와 현재 기준 목록, 이름표 순서가 바뀐 뒤의 이름과 최신 상태를 확인하게 했다(`ddd46d1c5`). 관리·백업 병합 뒤 `mvg web` 51916103322에서 형식 검사, 린트, 286개 파일의 단위 시험 2,661건과 빌드가 통과했다. 건너뜀과 실패는 없었다. 같은 `mvr` 브라우저 묶음은 20건 통과, 1건 건너뜀, 1건 실패였다. 위 마지막 사례에서 폴더 표시 이름을 경로로 썼다. 실제 보관 경로로 바꿨다(`46d453bff`). 두 번 모두 이상 영역 학습 환경이 있어 그 환경이 없는 경우를 건너뛰었다.

### 학습 회차까지 합친 뒤 한 화면 검사

- `mvg web` 51916927220(`5b5b41ba3`)에서 형식 검사, 린트, 단위 시험 288개 파일 2,683건과 빌드가 통과했다. 건너뜀과 실패는 없었다.
- `mvr`의 모의 서버에서 15개 파일 133건이 모두 통과했다. `web/e2e` 아래에서 `.spec.ts`를 생략한 목록은 `training-state`, `today`, `data-ux`, `train`, `sf-train`, `training-curves`, `training-failure-wording`, `result-decision`, `result-fixes`, `result-notices`, `copy-result`, `operation`, `evaluation-charts`, `help-report`, `review-steady`이다.
- `mvr` 실제 서버에서 첫날의 되돌리기·양품 지정·후보 시간, `training-facts.spec.ts` 두 경우, 촬영용 임시 시험을 골라 5건 통과, 1건 실패였다. 양품 지정 두 경로가 모두 통과했다. 아래 실패는 시간을 기록한 시험 자료의 사전 학습 파일 설정이 서버와 달랐다. 같은 설정으로 맞추고 따로 실행해 1건 통과했다(`991df08fb`). 이상 영역용 환경을 지정하지 않은 처음부터 학습 화면은 따로 실행해 2건 모두 통과했다.

- `e2e-http/first-day.spec.ts` · 기본 학습은 지금 비교할 모든 후보의 기록이 있을 때만 합한 시간을 보인다

- `mvr`에서 시작 목록과 예제 시간 수정을 마치고 첫날의 후보 합계, 양품 이름표, 촬영용 시험을 다시 실행해 3건이 통과했다. 두 크기에서 목록의 안내가 ‘다음: 양품 이름표 확인’으로 바뀌었고 눌러서 바로 답할 수 있었다.
- `mvr`에서 마지막 코드 `a9335de0b`의 웹 형식 검사, 린트, 단위 시험 288개 파일 2,684건과 빌드가 통과했다. 실패와 건너뜀은 없었다.
- `mvg http` 51917422127(`991df08fb`)은 보고 시점에 실행 중이었다. `web/e2e-http` 아래 `training.spec.ts`, `journey.spec.ts`, `training-curves.spec.ts`, `evaluation-sheet.spec.ts`, `first-day.spec.ts`, `training-facts.spec.ts` 여섯 파일의 결과는 아직 집계하지 않았다. 이 실행에는 이후의 시작 목록 연결과 예제 시간 수정이 들어 있지 않다.

`mvr`에서 생성기 세 개(`generate_api_types.py`, `generate_web_api_types.py`, `generate_assistant_coverage.py`)의 `--check`와 브라우저 시험 35개 파일 및 화면 코드 12개 파일의 형식 검사를 통과했다. `doubled-names.py`의 검사 위치를 개발 서버의 이 작업 폴더로 지정했다. `5c2292bb5`와 다른 파이썬 파일 311개에서 새로 중복된 이름은 없었다.

### 화면을 직접 확인한 결과

실제 서버에서 시험용으로 만든 프로젝트를 열어 1366×768과 1920×1080 두 크기의 화면을 확인했다. 낮은 학습 화면의 배치는 모의 서버로도 확인했다. 촬영 파일은 저장소에 넣지 않았다.

- 오늘 화면에는 자동 합격 보류와 근거 보기, 이어하기가 나뉘어 있다. 갱신과 폴더 다시 읽기로 양품 지정이 비었을 때 학습에는 보류 이유와 사진과 이름표로 가는 링크가 한 번 나온다. 그곳에 비어 있는 선택란이 하나 보인다. 12장을 옮긴 뒤 되돌리기 줄은 양품 질문의 세 단추 위에 따로 놓였다.
- 학습 화면에서 사전 학습 파일이 없는 검출, 사진 수 부족과 양품 지정 필요 안내를 확인했다. 처음부터 학습할 때는 최대 25회, 기본 모델만 쓸 때는 후보를 비교하지 않는 이유가 보이고 강도 선택은 없었다. 1366×768, 1366×650, 1280×720, 1920×1080에서 확인란과 시작 단추가 첫 화면 안에 함께 있었다. 낮은 창에서 긴 안내의 뒷부분과 등록 단추는 내려서 읽어야 한다. 시작 줄이 답변을 가리지 않았다.
- 결과의 놓친 불량 0장 옆에는 자동 합격 보류가 남고, 폴더 검사에서 합격 후보를 전부 재검한다는 안내가 보였다. 운영 현황에서 운영 모델을 지정하기 전 상태와 백업 안내를 구별할 수 있었다.
- 평가표의 확대 가능 사례는 160장 중 불량 100장, 놓침 0장, 상한 4.9%, 재검 160장에 12분이었다. 놓침이 없더라도 보장할 수 없음을 알린다. 보류 사례는 163장 중 불량 101장, 놓침 1장, 미확인 2장, 상한 6.3%, 재검 161장에 12분 5초였다. 보류 이유와 조치가 나란히 보였다. 근거를 펼치면 두 크기 모두 합격 98%, 불합격 60%와 기준 고정 시점을 읽을 수 있었다. 모델이 없으면 연결할 곳을 안내하고 기간에 잘못된 날짜가 있으면 설명과 함께 저장을 막았다.

### 실행한 백엔드 파일

파일명에서 `backend/tests/test_`와 `.py`를 생략했다.

- 첫 묶음 — `a_good_role_without_its_label_ends_2026_12_26`, `a_name_that_looks_like_the_good_label_2026_12_26`, `api_v2`, `api_v2_audit_contract`, `assistant_photo_edits`, `assistant_product_journeys`, `assistant_task_preview`, `automatic_training`, `automatic_training_restart`, `crosscheck_explain_2026_12_20`, `crosscheck_firstday_2026_12_22`, `crosscheck_join_2026_12_23`, `crosscheck_paths`, `crosscheck_verdict`, `day_one_calibration`, `day_one_routing`, `drift_watch`, `evaluation_proves_its_photos_2026_12_25`, `every_page_answers_as_the_doors_2026_12_26`, `label_quality`, `model_identity_after_a_move_2026_12_24`, `model_without_the_good_class_2026_12_26`, `normal_label_revision`, `normal_label_upgrade`, `only_the_learned_good_class_passes_2026_12_26`, `operating_model`, `patch_classification`, `photo_hold_gap_2026_12_22`, `project_settings_reload`, `unreadable_action_2026_12_25`, `v2_data_readiness`, `v2_enhancement`, `v2_explanations`, `v2_synthetic_defects`
- 둘째 묶음 — `acceptance_object_ids`, `api_v2_report_cover`, `api_v2_reports`, `crosscheck_evalsheet_2026_12_22`, `crosscheck_existing_evalsheet_2026_12_22`, `crosscheck_join_2026_12_23`, `crosscheck_resultcounts_2026_12_22`, `evaluation_sheet_basis`, `evaluation_sheets`, `one_verdict_at_every_exit`, `pass_progress`, `review_counts`, `kept_line_photos`, `line_inference`, `v2_operation_trends`
- 마지막 묶음 — `automatic_training`, `training_from_nothing`, `training_rounds`, `progress_estimate`, `candidate_before_its_answer`, `automatic_training_restart`, `search_the_server_chooses`, `reason_of_the_photo`, `day_one_routing`, `training_rounds_engine`, `evaluation_sheet_basis`, `evaluation_sheets`, `crosscheck_evalsheet_2026_12_22`, `crosscheck_existing_evalsheet_2026_12_22`, `pass_progress`, `review_counts`, `evidence_outlook`, `api_v2_report_cover`, `api_v2_reports`, `team_contents_names_2026_12_23`, `acceptance_backup`, `backup_holds_what_it_lists_2026_12_25`, `backup_restore_review_2026_12_22`, `restore_ends_carried_passes_2026_12_23`, `team_restore_decisions`, `team_restore_photos`, `team_restore_receipts`, `e08_backup_recovery`, `e08_restore_recovery`, `rollback_set_aside_2026_12_22`
- 공개 검사에서 제외한 파일 — `review_security_third_2026_12_22`, `review_security_third_c_au_manual_a_2026_12_23`, `review_security_third_c_au_manual_a_mounted_2026_12_23`, `review_security_third_c_fx_verdictout_1_2026_12_23`, `review_security_third_ft_adminops_1_2026_12_22`, `review_security_third_fx_linehard_1_2026_12_22`, `review_security_third_fx_verdictout_1_2026_12_22`, `review_security_third_rc_guard_1_2026_12_22`, `review_security_third_rc_line_1_2026_12_22`, `review_security_third_rc_perf_1_2026_12_22`


## 다음 병합에서 확인할 일

- `fx-evalinput-1`의 시작 거절 안내는 바뀐 확인란을 쓰고, `fx-evalsplit-1`의 `HeldOutNote`, `PassLineNote`와 기존 `LargePhotoNote`, `StartConfirmation`을 함께 둔다. 현재 기준본에는 별도 `PassLineNote`가 없다.
- `fx-secondcheck-1` 다음 변경과 `fx-secondlabel-1`은 두 사람의 확인과 이름표를 다시 대조한다. `ft-resultcounts-1`, `fx-papers-1`은 평가표에서 현재 판정으로 확인 대기를 세는 줄을 유지한다.
- `rc-drift-1`, `rc-explain-1`, `rc-astra-1`에서 판정 기록, 양품 답변에 쓰는 번호, 학습 소요 기록과 경로를 다시 확인한다. `au-copy-1`에서 첫 안내를, `fx-smallrows-1`에서 작은 화면의 시작 줄 시험을 유지한다.
- 처음에 뒤로 남겼던 `fx-rounds-1`과 운영 백업 목록은 이번 추가 병합에서 처리했다.

## 확인하지 않은 범위와 정리

전체 백엔드 시험은 통합 시 한 번에 실행하기로 해 여기서는 돌리지 않았다. 앞선 묶음 전체를 마지막 커밋에서 다시 실행하지 않았다. 최종 변경은 실패한 사례와 관련 사례로 확인했다. 전체 브라우저 시험, 모든 역할의 실제 팀 서버 화면, 실제 생산 사진과 장치, 그래픽 장치 학습, 장시간 부하나 갑작스러운 전원 차단은 확인하지 않았다. 대기열이 찼을 때 생략한 사진은 원본까지 사라지면 뒤늦게 비교할 수 없다.

개발 서버에서 직접 시작한 백엔드 시험, 브라우저와 그 시험 서버, 생성기와 웹 검사 프로세스가 모두 종료됐다. 작업 폴더와 임시 폴더에 남은 프로세스를 조회해 0개임을 확인하고 `mvr --drop`으로 두 폴더를 정리했다. 호스팅 검사는 계속 실행 중이다.

## 후속 확인 · 진행 목록과 사진 보관

이전 보고 때 실행 중이던 `mvg http` 51917422127은 46건 통과, 2건 건너뜀, 실패 0건으로 끝났다고 전달받았다. 다시 돌리지 않았다.

- `3b5e0f626`에서 진행 목록은 한 시점의 `mes.field_tallies`와 `mes.field_tally_rows`를 읽는다. `field_evidence.word`가 남긴 값으로 부품마다 첫 불량 확정 시각을 구하고, 한 장이라도 놓친 부품은 뺀다. 첫 사진의 배정 시각은 가장 앞선 `place`의 기록에서 읽는다. 집계가 없거나 손상된 배정 때문에 부품 연결을 신뢰할 수 없으면 원본으로 계산한다. `test_kept_progress_matches_the_records_after_each_decision`에서 같은 부품의 여러 사진, 묶음 연결, 놓침, 불합격 취소, 두 번째 의견 대기와 확정, 보류와 제외, 배정 손상과 복구, 뒤늦은 판정 변경을 단계마다 원본과 대조했다.
- `042d070a8`에서 라인 사진을 처리하는 스레드는 화소 파일이 잠겼을 때 기본 15초까지 기다린다. 라인 응답은 이 스레드를 기다리지 않는다. 폴더 검사의 대기는 계속 0초다. `3f7407d0a`에서 실행 중인 시험 서버를 백업하기 전에 판정과 사진 저장을 마치고 백업 중 보관 기간 정리를 막았다. 실제 백업과 복원 코드는 그대로다.

개발 서버에서 `mvr`로 한 프로세스만 실행했다. 한 기준에 부품마다 사진 한 장씩 합성하고, 불량으로 확정하지 않은 나머지는 확인 대기로 뒀다. 집계표를 만든 뒤 같은 연결에서 `confirmed_parts`를 5회 호출하고 원본 계산을 1회 실행했다. 표에는 조회 직전 서버의 1분 평균 부하와 초 단위 시간을 적었다. 집계표 작성 시간은 제외했다. 세 경우 모두 부품 수와 첫 배정 시각이 같았다.

|사진 수|불량 확정 비율|부하|집계표 중앙값|집계표 최댓값|원본 계산|
|---:|---:|---:|---:|---:|---:|
|10,000|1%|6.16|0.00144|0.00212|0.26492|
|100,000|1%|6.23|0.01051|0.01188|2.99611|
|100,000|100%|6.19|0.06338|0.06459|3.58129|

`mvr`에서 복원 시험 `test_the_first_start_after_a_restore_ends_the_passes_an_earlier_version_carried`의 `[earlier]` 10회, `[present]` 9회가 모두 통과했다. 진행 목록과 화소 저장을 먼저 확인한 33건도 모두 통과했다. 아래 묶음과 겹치므로 합산하지 않았다.

마지막 코드 `3b5e0f626`에서 `mvr`로 아래 9개 파일을 네 프로세스에 나눠 실행했다. 574건 통과, 예상 실패 11건, 건너뜀과 실패 0건이었다. 파일명은 `backend/tests` 아래 기준이다.

- `test_pass_progress.py`, `test_field_tally_2026_12_24.py`, `test_field_evidence.py`, `test_crosscheck_resultcounts_2026_12_22.py`에서 262건 통과, 마지막 파일의 기존 예상 실패 11건이 유지됐다.
- `test_evaluation_sheet_basis.py`, `test_evaluation_sheets.py`, `test_crosscheck_evalsheet_2026_12_22.py`에서 198건이 통과했다.
- `test_server_care_2026_12_22.py`에서 86건, `test_backup_restore_review_2026_12_22.py`에서 28건이 통과했다.

전체 백엔드 시험과 백업 중단 시험은 이번에 실행하지 않았다. 개발 서버의 작업 폴더와 임시 폴더에 남은 프로세스가 없는 것을 확인하고 `mvr --drop`으로 정리했다.

## 세 번째 확인 · 평가표의 미해결 위험과 부품별 확인 속도

`895c4d3fb`까지 브랜치를 앞당긴 뒤 두 곳을 고쳤다.

- `0b419a2c6`에서 평가표는 기간을 자르기 전에 라인, 폴더 검사, 삭제된 검사의 사진 색인을 읽는다. 다른 기록에서 불합격 의견이 남아 있을 수 있는 사진과 파일명을 추린다. 현재 기준에서 합격 후보이고 아직 결론이 나지 않은 기록이면 첫 보류 사유와 별개로 `Stops.rejected`에 묻는다. 이 함수가 `carried.standing`과 `verdicts.against_pass`로 확인한다. 사진의 화소를 기록하지 않던 옛 검사도 판정 때와 같이 원래 검사를 확인할 수 있도록 후보에 남긴다.
- 이전 모델의 라인 기록 때문에 사람의 합격도 다시 확인해야 하는 경우, 다른 폴더 검사에서 불합격한 경우, 삭제한 검사의 불합격이 남은 경우를 시험했다. 각각 기준 확정 전, 확정 후, 선택 기간 밖에서 위험 1장으로 확대를 보류한다. 다른 기록의 불합격을 번복해 판정에서 더는 막지 않으면 위험이 사라진다. 해당 기록 자체의 불합격은 계속 놓침으로 센다. 같은 사진이어도 합격 후보가 아니거나 다른 사진이면 위 함수를 호출하지 않는지도 확인했다.
- `114a0f231`에서 진행 목록은 `field_tally_units.caught`가 1인 부품만 골라 그 부품에서 처음 불량을 확정한 시각을 쓴다. 집계가 없으면 원본에서 `field_evidence.word`로 읽고 묶음, 같은 사진, 부품 번호를 연결한다. 집계에 들어가는 사진 중 한 장이라도 제외, 근거 사용 금지, 표본 밖, 놓침에 해당하면 그 부품은 빠진다. 손상된 배정의 연결도 판정처럼 보수적으로 유지한다. 같은 부품의 다른 사진을 바꾸며 매번 두 계산을 대조했다. `test_pace_excludes_the_whole_ineligible_part`가 이제 판정과 같이 0개를 내므로 이 사례만 엄격한 예상 실패에서 일반 시험으로 바꿨다.

### 자동 합격 화면에서 수와 문구를 정하는 곳

- 저장 평가의 장수와 놓침은 `designation.stored_pass_facts`, 최소 장수는 `minimum_defects`에서 온다. `routing_forecast`는 최소 장수와 `has_misses`로 저장 평가 충족 여부를 표시한다. 진행 목록은 놓침, 오분류, 위치를 찾지 못한 수를 각각 0과 비교한다. 비교한 불량이 없으면 미측정이다.
- 현장 부품 수는 `field_evidence.permission`이 집계한 잡은 수와 놓친 수의 합이다. 앞선 확인이 남아 있으면 그 뒤에 잡은 불량은 앞선 확인이 끝나야 반영한다. 상한은 `sequential_gate.upper95`, 필요한 추가 불량 수는 같은 모듈의 `needed`로 계산한다. 진행 목록도 같은 목표, 놓침, 전체 불량 수로 `needed`를 부른다. 재지정 뒤에는 `reentryEvidence`에서 새 부품의 남은 수, 놓침, 양품을 따로 읽는다.
- `pass_progress.build`는 현장과 재지정 중 남은 수가 더 큰 쪽을 쓴다. 최근 14일과 재지정 이후가 겹치는 기간에서 처음 확정한 부품 수로 속도를 구한다. `pace`는 3일, 5개가 안 되거나 앞선 확인 대기 또는 다른 차단 조건이 있으면 예상 일수를 내지 않는다. 예상 일수는 놓침이 없을 때 필요한 수를 채울 때까지의 추정치다. 재지정 전에 받은 부품을 뒤늦게 확정한 경우의 시간 경계는 그대로다.
- `progressSummary`는 서버의 조건 중 `met`만 세고, 보류인데 모두 충족으로 보일 때는 서버가 `other`를 남긴다. `PassEvidence`는 서버의 사유와 검증 상태를 읽는다. `totalNeed`는 남은 수가 0이고 보류 사유가 없을 때만 충족이라고 쓴다. 현장 근거 충족은 `verified`, 실제 허용은 저장 평가, 현장 근거와 그 밖의 보류를 적용한 검사 정책에 따른다. 접힌 카드의 ‘자동 합격이 열립니다’ 문구는 저장 평가 기준 충족을 전제로 현장 정책의 추가 필요량을 표시한다. 이때 전체 조건을 다시 검사하지 않는다. 추정치가 허용을 결정하지 않는다.

### 개발 서버에서의 시간

`mvr`로 한 번에 한 프로세스를 실행했다. 아래 시간은 초 단위이며 부하는 각 조회 직전 서버의 1분 평균이다. 합성 기록을 쓰는 시간은 제외했다.

평가표는 합격 후보 99,000건과 같은 사진을 본 이전 모델 1,000건을 넣었다. 이전 모델의 불합격이 0건, 1,000건인 상태에서 각각 미리보기 결과 캐시를 비우고 HTTP 시험 클라이언트로 5회씩 호출했다.

|다른 기록의 불합격|변경 전 부하|변경 전 중앙값|변경 후 부하|변경 후 중앙값|위험 사진 수 변화|
|---:|---:|---:|---:|---:|---:|
|0건|7.13~7.27|5.507|6.30~6.58|5.522|0 → 0|
|1,000건|7.12~7.27|5.363|5.86~6.20|5.309|0 → 1,000|

진행 목록은 앞선 확인과 같은 자료 구성으로 집계표를 5회 읽고 원본을 1회 읽었다. 세 경우 모두 부품 수와 첫 사진 배정 시각이 일치했다.

|사진 수|불량 확정 비율|부하|집계표 중앙값|집계표 최댓값|원본 계산|
|---:|---:|---:|---:|---:|---:|
|10,000|1%|5.54|0.00067|0.00118|0.20204|
|100,000|1%|5.58|0.00895|0.01067|2.40619|
|100,000|100%|5.82|0.07167|0.13101|3.13057|

### 확인한 범위와 남은 점

진행 목록을 읽을 때 유의할 기존 예상 실패가 남아 있다. 재지정 전 접수하고 그 뒤 확정한 부품은 새 근거에서 빠져도 속도에는 들어갈 수 있다(`test_pace_uses_the_receipt_boundary`). 당일 자료만 있을 때 기록이 없다고 표시할 수 있다(`test_pace_first_day_has_records`). 재지정 뒤 불량을 한 개도 비교하지 않았는데도 놓침 0개 조건을 충족으로 표시한다(`test_reentry_misses_need_a_denominator`). 저장 평가를 요약과 진행 목록에서 따로 읽어 그 사이에 변경하면 수가 달라질 수 있다(`test_write_between_forecast_and_progress`). 저장 평가가 없을 때의 요약 수와 합격선을 바꿨다가 되돌릴 때의 근거도 기존 예상 실패로 남았다. 이번에는 부품을 제외하는 규칙과 다른 기록의 불합격만 고쳤다.

`mvr`의 집중 시험은 6건 모두 통과했다. 이어 `114a0f231`에서 9개 파일을 실행해 481건 통과, 예상 실패 10건, 실패 1건, 건너뜀 0건이었다. 실패한 `backend/tests/test_crosscheck_evalsheet_2026_12_22.py::test_model_switch_and_size_limit`는 `-p no:mv_free_apps`로도 1건 실패했다. 원장 읽기 함수에 기준을 이름으로 넘기면 인수의 위치만 받는 두 시험의 대역이 거부했다. `92b1c681f`에서 기준도 위치로 넘기고 시험의 기대값은 유지했다.

개발 서버의 실제 백엔드와 웹을 연결해 임시 브라우저 시험 `다른 기록의 불합격과 집계에서 제외한 부품`을 실행했다. 처음에는 웹 의존성이 없어 시험 시작 전에 중단됐다. 설치 뒤 첫 실행은 시험 자료에 운영 모델의 파일 정보가 등록되지 않아 1건 실패했다. `calibration_fixture`와 `open_gate_fixture` 사이에서 임시 자료에만 지정 당시 파일 정보를 기록했다. 기존 시험 도우미는 바꾸지 않았다. 이어 1건 통과했고, `3988a5444`에서 평가표 안내와 매뉴얼에 다른 기록의 불합격을 명시한 뒤 `92b1c681f`에서 문구까지 다시 확인해 1건 통과했다. `messages.evaluation.ts`의 Prettier 검사도 통과했다.

1366×768과 1920×1080에서 두 화면을 원래 크기로 봤다. 품목 평가표는 놓친 불량 0개여도 미해결 합격 후보 1장과 확대 보류가 맨 위에 함께 보였다. 다른 기록의 불합격을 설명한 문장과 결정 기록 링크가 잘리지 않았다. 결과 확인에서 자동 합격 근거를 펼쳤다. 불량 부품 20개 중 하나에 제외 사진을 연결하니 표와 진행 막대 모두 97개 중 19개, 남은 수 78개였다. 최근 10일에 19개, 예상 약 42일과 허용을 보장하지 않는다는 문장이 겹치지 않았다.

마지막 코드 `92b1c681f`에서 `mvr`로 백엔드 시험을 네 프로세스에 나눴다. 아래 10개 파일에서 **526건 통과, 기존 예상 실패 10건, 실패와 건너뜀 0건**이었다. 앞서 실행한 수는 합산하지 않았다. 파일명은 `backend/tests` 아래 기준이다.

- `test_pass_progress.py`, `test_field_tally_2026_12_24.py`, `test_field_evidence.py`, `test_crosscheck_resultcounts_2026_12_22.py`에서 263건 통과, 마지막 파일에서 예상 실패 10건.
- `test_evaluation_sheets.py`에서 74건 통과.
- `test_evaluation_sheet_basis.py`, `test_crosscheck_evalsheet_2026_12_22.py`에서 129건 통과. 모델 변경과 10만 건 제한 시험도 통과했다.
- `test_carried_decisions.py`, `test_review_counts.py`와 `test_one_verdict_at_every_exit.py`의 `test_every_way_out_has_a_row`, `test_every_exit_says_the_same`에서 60건 통과.

전체 백엔드와 웹 단위 시험, 호스팅된 실행은 하지 않았다. 검토용 별도 브랜치의 두 파일은 읽기만 했다. 두 사람 확인과 열람 권한은 변경하지 않았다. 합성 자료로만 측정했으며 실제 라인과 동시에 기록을 쓰는 부하 시험은 하지 않았다. 개발 서버의 작업 폴더와 임시 폴더에서 남은 프로세스가 없는 것을 확인하고 `mvr --drop`으로 정리했다.

## 네 번째 확인

- 평가표와 미리보기는 같은 사진의 불합격만 미해결 위험으로 센다. 후보를 찾을 때도 파일명은 쓰지 않는다. 다른 사진의 파일명만 같으면 0건, 같은 사진이 다른 이름으로 불합격이거나 삭제된 검사에서 불합격이면 1건이었다. 같은 기록의 이전 불합격과 라인·복사본의 파일명 확인은 그대로 뒀다.
- 개발 서버에서 `mvr`로 합성 기록 10만 건 중 1%를 불합격으로 두고 CPU 한 프로세스에서 캐시를 비워 미리보기를 다섯 번 열었다. 위험은 매번 1,000건이었다. `f98a9f928`에서 5.291~5.601초, 중앙값 5.374초로 앞선 5.309초보다 약 1.2% 길었다(1분 평균 부하 5.27~5.45). 이전 범위와 겹치지만 같은 속도라고 단정할 수 없다.
- 개발 서버에서 `mvr`로 같은 사진·파일명 재사용·철회와 기간 밖 위험을 확인한 8건이 통과했다. 뒤의 파일 단위 실행과 합산하지 않았다.

### 사진을 읽는 서비스의 시작과 종료

앱만 만들면 스레드와 자식 프로세스를 시작하지 않는다. 서비스가 시작되면 사진을 받을 준비를 하고, 처음 읽을 때 공통 `session_isolation()`으로 자식 프로세스를 띄운다. Linux에서는 자식이 스스로 우선순위를 낮춘다. 종료 때는 새 쓰기를 막고 대기 사진을 버리며 자식 프로세스가 끝난 것을 확인한다. 서비스가 없으면 `note()`는 사진을 넘기지 않고 `drain()`도 바로 돌아온다. 같은 앱을 다시 시작하면 새 사진이 저장됐다. 해독 중이거나 다른 작업이 저장소를 읽거나 쓰는 동안 서비스를 끝냈을 때는 뒤늦은 결과와 대기 사진이 저장되지 않았다.

개발 서버에서 `mvr`로 앱 생성 시 스레드를 시작하지 않도록 고친 뒤 `test_acceptance_disk_faults.py` 11건과 `test_acceptance_kill_{backup,import,label,operation}.py` 4건이 통과했다. 실패는 없었고 `MV_FAULT_FULL=1`이 필요한 학습·검사 중 디스크 부족 2건은 건너뛰었다. 저장소 잠금 대기 중 종료 처리와 자식 프로세스 격리까지 반영한 뒤에는 이 다섯 파일을 다시 실행하지 않았다.

최종 수정 전 네 프로세스의 `mvr` 실행은 845건 통과, 14건 실패, 건너뜀 0건이었다. `backend/tests`에서 다음을 실행했다.

- `test_evaluation_sheets.py`, `test_pass_progress.py`, `test_field_tally_2026_12_24.py`, `test_inspection_shutdown_2026_12_26.py`, `test_line_inference.py`, `test_service_s1_09.py::test_every_owned_child_is_launched_through_session_isolation` 284건 통과.
- `test_evaluation_sheet_basis.py`, `test_crosscheck_evalsheet_2026_12_22.py` 134건 통과.
- `test_rejected_picture_elsewhere_2026_12_25.py`, `test_deleted_reject_2026_12_23.py`, `test_carried_decisions.py`, `test_server_care_2026_12_22.py` 220건 통과.
- `test_copy_folders_follow_2026_12_23.py`, `test_line_join_2026_12_23.py` 207건 통과, 14건 실패.

원장을 잃은 상황을 만드는 시험은 서비스를 닫기 전에 검사 스레드부터 끝낸다. 이때 대기열이 비어 있으면 사진을 기다리는 스레드가 종료 신호를 보지 못해 `loops_end`에서 `AssertionError: line-photo-pixels`가 났다. `mvr`에서 `-p no:mv_free_apps`로 아래 14건만 반복해도 모두 같은 이유로 실패했다. 시험의 종료 조건은 그대로 두고 사진이 오지 않아도 공통 종료 신호를 확인하게 고쳤다.

```text
backend/tests/test_copy_folders_follow_2026_12_23.py::test_a_copy_made_for_a_download_is_found_by_its_receipt[lost-rejected]
backend/tests/test_copy_folders_follow_2026_12_23.py::test_a_copy_made_for_a_download_is_found_by_its_receipt[lost-taken back]
backend/tests/test_copy_folders_follow_2026_12_23.py::test_a_file_that_was_moved_into_the_pass_folder_is_found_there[lost-sorted]
backend/tests/test_copy_folders_follow_2026_12_23.py::test_a_file_that_was_moved_into_the_pass_folder_is_found_there[lost-watch]
backend/tests/test_copy_folders_follow_2026_12_23.py::test_a_file_that_was_taken_from_the_pass_folder_is_told_after_the_ledger_was_lost
backend/tests/test_copy_folders_follow_2026_12_23.py::test_a_publication_the_server_did_not_finish_gets_its_receipt_at_the_start
backend/tests/test_copy_folders_follow_2026_12_23.py::test_a_reject_that_had_not_moved_its_file_takes_it_out_at_the_start[a lost ledger-sorted]
backend/tests/test_copy_folders_follow_2026_12_23.py::test_a_reject_that_had_not_moved_its_file_takes_it_out_at_the_start[a lost ledger-watch]
backend/tests/test_copy_folders_follow_2026_12_23.py::test_the_loop_takes_out_a_pass_of_the_model_that_only_its_receipt_knew[a hold of the model-a lost ledger-sorted]
backend/tests/test_copy_folders_follow_2026_12_23.py::test_the_loop_takes_out_a_pass_of_the_model_that_only_its_receipt_knew[a hold of the model-a lost ledger-watch]
backend/tests/test_copy_folders_follow_2026_12_23.py::test_the_loop_takes_out_a_pass_of_the_model_that_only_its_receipt_knew[the picture is rejected elsewhere-a lost ledger-sorted]
backend/tests/test_copy_folders_follow_2026_12_23.py::test_the_loop_takes_out_a_pass_of_the_model_that_only_its_receipt_knew[the picture is rejected elsewhere-a lost ledger-watch]
backend/tests/test_copy_folders_follow_2026_12_23.py::test_the_loop_takes_out_a_persons_pass_that_only_its_receipt_knew[a lost ledger-sorted]
backend/tests/test_copy_folders_follow_2026_12_23.py::test_the_loop_takes_out_a_persons_pass_that_only_its_receipt_knew[a lost ledger-watch]
```

수정 뒤 개발 서버에서 `mvr`로 위 14건과 `test_evaluation_sheet_basis.py`(빈 대기열에서 종료하는 시험 포함), `test_inspection_shutdown_2026_12_26.py`, `test_service_s1_09.py::test_every_owned_child_is_launched_through_session_isolation`을 실행했다. **125건 통과, 실패와 건너뜀 0건**이었다. 앞서 통과한 나머지 파일은 반복하지 않았다. `generate_api_types.py`, `generate_web_api_types.py`, `generate_assistant_coverage.py`의 `--check`가 모두 통과했다. 전체 백엔드, 호스팅 실행, 브라우저와 Windows에서는 확인하지 않았다. 개발 서버 작업 폴더와 임시 폴더에 남은 프로세스가 없음을 확인하고 `mvr --drop`으로 정리했다.
