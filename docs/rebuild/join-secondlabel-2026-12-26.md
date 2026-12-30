# 양품 이름과 판정 경로 통합 기록

공동 작업본 `d2aca5db1`에 검토가 끝난 `f253ceea3`을 합쳤다. 두 부모를 둔 병합은 `2b2c15a53`이다. 제품과 시험의 마지막 변경은 `b9733070e`다. 실행마다 확인한 코드와 범위를 아래에 적었다. 다시 실행한 항목이 겹치므로 실행별 수를 더하지 않는다.

## 판정 원칙

다른 이름표의 옛 이름을 새 이름으로 쓰려고 하면 저장하기 전에 409로 거절한다. 무엇을 바꿔야 하는지 이름을 들어 한 문장으로 알린다. 이미 그런 상태로 남은 프로젝트도 이름을 읽을 때마다 다른 이름표가 쓴 이름을 뺀다. 시작하거나 외부에서 복원한 프로젝트를 처음 열 때는 목록과 이름 변경 이력 양쪽에서 그 이름을 끝내고 예외를 거둔다. 이때 양품 설정 번호가 바뀌므로 이전 설정으로 진행하던 검사에서 이미 합격한 사진도 재검 대상이 된다. 새 요청을 거절했을 때와 양품 이름표가 자기 이름으로 돌아갈 때에는 번호를 올리지 않는다.

현재 양품에 해당하는 모델 클래스가 정확히 하나여야 한다. 이 조건을 만족해도 그 모델의 학습 기록에 있는 합격 기준이 **그 클래스**를 지정해야 자동 합격할 수 있다. 판독이 안 되는 평가의 놓친 불량 수는 알 수 없음으로 남긴다.

## 충돌 45개 파일, 104곳

번호는 생성 파일을 뺀 나머지 99곳을 파일명 순서로 읽은 순서다. 같은 파일에 여러 판단이 있으면 함께 적었다.

|위치|결정|
|---|---|
|1–6 `designation.py`|모델 파일 변경과 평가 판독 불가를 각각 유지했다. 시작 순서는 기존 역할 전환, 이력과 사진 수를 읽는 `_end_taken_names`, 사라진 양품을 해제하는 `_end_missing_role`, 저장 후 `_repaired` 기록이다.|
|7–9 `field_learning.py`, `home_summary.py`|원본 대조와 등록 직전 재확인을 유지하고 분류 제안은 지금의 이름으로 돌린다. 시작 화면은 다른 모델의 평가가 손상돼도 남은 프로젝트를 보여 준다.|
|10–11 `inspection.py`|공동 작업본의 가려진 검사 영역과 변경 감시 우선순위를 한 장 판정에도 적용했다. 합격을 거두는 조건은 `hold_pass`로 모았다.|
|12–14 `label_exchange.py`, `label_requests.py`, `lifecycle.py`|기존 사진에 붙일 종류는 새 사진을 등록하기 전에 검사한다. 확인 요청의 기존 원본과 표시를 보존하고 이전 기록을 다시 읽는 절차를 살렸다.|
|15–16 `localization_gate.py`|이미 확보한 모델 파일을 쓰고 검출 평가는 공통 판독기를 거친다. 평가 대기와 읽기 실패를 구별한다.|
|17–22 `missed_evidence.py`|저장 평가를 검사하는 경로와 기록 시점 이후 이름 변경만 따라가는 경로를 합쳤다. 현재 양품과 기록 당시 불량이 겹친 사진은 불량 기록을 지우지 않는다.|
|23–26 `packages.py`, `patch_family.py`, `photo_pages.py`, `report_tables.py`|포장 전 판정 확인, 평가 작업 대기, 사진 저장 직후 작업 종류에 맞는 확인 상태, 기준·결과·놓친 사진의 별도 판독을 모두 유지했다.|
|27–29 `review_queue.py`|검사 사진을 먼저 읽는 조건, 불량을 양품으로 바꾸는 요청의 세부 정보, 학습 전 이름표 확인과 확인 결과를 함께 남겼다.|
|30–36 `routes.py`|양품 설정 번호를 확인하고 놓친 불량을 읽은 뒤 요청자가 확인한 건수까지 검증한다. 사진으로 생기는 이름을 먼저 검사한다. 삭제할 때는 이름을 지우기 전에 구한 `was_normal`을 사용한다. 학습 전 장치와 이름표 확인도 둘 다 거친다.|
|37–44 `routes.py`|판독할 수 없는 수치, 한 장의 파일 고정과 재확인, 클래스 수와 학습 기준 검사, 이상 탐지 결과 판독을 유지했다. 재평가에는 현재 이름 목록과 변경 이력, 양품 선택 필요 여부를 함께 기록한다.|
|45–49 `routing_forecast.py`, `segmentation.py`|예측 화면은 한 모델의 판독 실패를 알 수 없음으로 처리한다. 영역 판정은 고정해 둔 평가와 설정을 함께 읽는다. 설정이 주어졌으면 사진마다 프로젝트를 다시 읽지 않는다.|
|50–53 `store.py`|같은 글자로 보이는 이름의 비교와 양품 역할 비교를 구별한다. `leaves_good_role_behind`를 유지하고 `label_taken`은 이력을 끝내는 구현 하나만 남겼다. `label_by_photo`와 호출부는 없앴다. 양품이 자기 이름을 되찾으면 별도 변경으로 세지 않는다.|
|54–57 `training_options.py`, `getitune_detection.py`|비교에서 현재 클래스와 학습 때의 클래스, 합격 기준을 구분한다. 검출 평가 파일 선택과 기존 모델 파일 고정, 검증 전용 평가 판독을 함께 적용했다.|
|58–63 `test_api_v2.py`, `test_crosscheck_labelask_2026_12_22.py`, `test_label_requests.py`, `test_operating_model.py`|설정 번호를 보낸 변경, 다른 이름표의 이름을 거절하는 응답, 학습 당시 놓친 불량과 현재 양품을 구분하는 기대값을 유지했다.|
|64–65 `limits.md`, `open_gate_fixture.py`|제한 사항을 이어 번호를 매겼다. 브라우저 자료의 행과 집계가 서로 맞도록 했다.|
|66–76 `designation.ts`, `hooks.ts`, `http/client.ts`, `http/index.ts`, `training.ts`, `types.ts`|모델 파일 변경과 저장 결과 판독 불가를 구분해 화면에 전달한다. 양품 변경은 화면이 본 설정 번호와 사람이 확인한 불량 건수를 함께 보낸다.|
|77–82 `exchange.ts`, `messages.evalcharts.ts`, `ClassificationBoard.tsx`|연결 이름을 비교할 때 건너뛴 항목을 제외한다. 비율 표기와 부분 평가 안내를 유지했다. 보드에서 확인 후 다시 보내는 요청도 처음 본 설정 번호를 쓴다.|
|83–91 `DetectionEditor.tsx`, `MaskCanvas.tsx`, `SegmentationEditor.tsx`, `useBoxEdits.ts`, `useNormalLabel.ts`|확인 요청 중 편집 제한, 삭제한 표시를 살피는 화면, 저장 응답의 그림과 현재 그림의 대조, 양품 설정 재확인을 유지했다.|
|92–99 `DesignateDialog.tsx`, `ReviewView.tsx`, `ThresholdPreview.tsx`|지정 창은 모델 파일 변경과 평가 판독 불가 모두 알린다. 판정 결과에서는 현재 확인 수와 일부만 읽은 결과를 구분한다.|
|생성 파일 5곳|`apiTypes.ts`와 `generated.ts`는 개발 서버에서 다시 생성해 가져왔다. `assistant-coverage.md`도 다시 만들었다.|

## 경계를 넘을 때 추가한 시험

- 이름을 직접 추가하거나 바꾸는 요청, 폴더 가져오기, 한 장·여러 장 이동, 재색인 모두 `test_earlier_good_name_by_a_photo_2026_12_26`에서 같은 표기와 대소문자 차이를 각각 확인한다. 과거 상태가 필요한 시험은 저장된 상태를 직접 구성한다. 현재 API로 그 상태를 만들지 않는다.
- `test_join_labels_2026_12_26`은 새 사진과 기존 사진의 이름표 가져오기, 제안 채택, 보드 이동과 되돌리기, 확인 요청 철회와 확정, 놓친 불량 사본을 다룬다. 이전 이름을 쓰지 않는 불량 사본은 원래 불량 종류를 유지한다. `test_api_v2_smartlabel::test_proposal_review`는 거절 뒤에도 제안과 마스크가 그대로인지 확인한다.
- 제외 사진을 복원할 때와 불량을 다시 읽을 때 사진이 기록된 시점부터 이름 변경을 따라간다. `test_excluded_photos_cannot_restore_a_defect_under_a_good_alias`는 거절한 사진이 제외 목록에 남는지 확인한다.
- `test_a_held_result_and_the_changed_folder_do_not_share_an_answer`는 판정용으로 고정한 정상 파일과 나중에 망가진 파일이 판독 결과를 공유하지 않는지 확인한다. 모델 행은 읽기 전용으로 쓰며, 판정 중 저장이 일어나면 다음 조회가 새 행을 읽는다.
- 한 장의 처리 순서는 원본 검사, 모델 파일 확보, 고정한 파일로 판정과 설명, 영역 재확인, 고정한 파일 안에서 `judge_single`이다. 모두 `store.one_reading` 안에서 한다. 마지막에 파일 변경과 중지 기록도 확인한다. 단일 사진은 표본을 새로 뽑거나 판정 기록을 남기지 않는다.
- `test_a_project_page_reads_the_rename_log_once`와 `test_the_log_is_read_once_per_question_and_again_after_a_change`는 한 요청에서 같은 이력을 다시 해석하지 않고, 같은 배열의 내용이 바뀌면 즉시 새로 읽는지 확인한다.

### 병합 직후의 변경과 확인 방법

- `f7ec81afb`는 열려 있는 확인 요청에 대해 편집을 잠그고, 원본 확인 시간과 양품 설정 번호를 모두 유지한다. `de57ae753`는 양품 설정 번호와 놓친 불량 수를 함께 보내는 요청을 HTTP 어댑터에서 확인한다. 사진 질문·표시·수정의 세 팀 시험과 웹 단위 시험에서 대조했다.
- `8935c4d0b`에서 사진 수에만 남은 이름을 현재 정책과 비교하도록 했다. `test_a_label_on_photos_alone_does_not_change_the_live_policy`에서 고정해 둔 정책과 같아야 한다. `8c292c5ef`에서는 예전 양품 이름을 이력 끝에 덧붙인다. `test_log_entries_after_a_miss_do_not_shift_when_a_legacy_alias_is_saved`에서 놓친 사진의 기록 위치가 바뀌지 않는지 확인한다.
- `f7d6e3ffd`는 `test_a_single_answer_does_not_outlive_the_files_or_region_it_read`에서 한 장을 처리하는 사이에 모델 파일과 검사 영역, 중지 상태가 바뀌는 경우를 확인한다. `24fa2e12d`는 위에서 대조한 고정 파일과 바뀐 폴더의 판독을 구분한다.
- `3d6571f8e`에서 불량 사본·제안 채택·가져오기, `1a4a7b7c7`에서 제외한 사진에 같은 거절을 적용했다. `9bb7cd5e1`은 안내를 한 문장으로 맞췄다. `5a8a729ab`에서 ‘여러 장을 옮기는 중 양품 이름이 바뀌면 이전 이름을 다시 만들지 않는다’를 브라우저로 확인한다.
- `bab2e0207`에 이력을 요청 안에서 공유하는 두 시험이 있다. `27fce3b4c`에 아래 다섯 가지 과거 상태를 추가했다. `101683ab8`과 `769013a8f`에서는 이미 문제가 있는 상태의 화면별 판정도 R368과 같은지 `test_model_without_the_good_class_2026_12_26`과 `test_every_page_answers_as_the_doors_2026_12_26`에서 확인한다.
- `71ec88739`에서 평가가 기록된 때의 이름과 현재 이름을 구분했다. `test_a_recorded_good_role_uses_the_names_of_then`과 `test_the_forecast_counts_the_other_spelling_as_a_defect`에서 저장 평가와 처리량을 각각 확인한다.

## 양품 이름을 어디서 읽는가

`normal_aliases` 원문과 `normal_names`, `project_normal_classes` 호출을 따로 찾았다. 이름표가 사진에만 남아 있어도 현재 역할을 물을 때는 사진 전체 또는 `store.without_photos`가 만든 이름 목록을 사용한다. 고정한 기준은 그 기준이 담고 있는 목록과 타 이름표의 이름을 사용한다.

- 원문을 쓰는 곳 중 `label_names`는 소유자 비교와 필터, `store`는 이름 변경·역할 해제·이력 정리, `designation`은 시작할 때 끝낼 이름과 변경 내용을 찾는다. `approval_revision`과 `acceleration`은 설정이 바뀌었는지를 비교한다. `model_manifests`는 학습 당시 이름과 변경 이력을 보관한다. `classification_assessment.read`는 기록 당시 이름 목록과 변경 이력을 같이 복원한다.
- `routes`는 설정 번호를 만들 때, 미리 새 역할을 대입해 볼 때, 재평가할 사진과 이력 복사 때 원문을 쓴다. 추가한 사용처인 `_import`는 놓친 불량 사본이라도 양품의 옛 이름을 새로 등록하지 못하게 막기 위해 필터 전 목록과 대조한다. 이 목록만으로 합격을 주지 않는다. `inspection.freeze_policy`와 `search_jobs.submit`은 필터를 거친 이름을 저장한다.
- `inspection.crossed_good_classes`는 검사 도중 바뀐 클래스 집합을 고정한 기준과 비교한다. `_classification_roles`는 현재와 고정한 설정을 구분한다. `inspection_region`의 평가 답·변경 검사·승인과 `packages.metadata`, `calibration.proposal`, `acceleration._normal`, `label_queue.Model`은 모델이 학습한 클래스의 역할을 확인한다. `verdict.project_normal_classes`에서 다른 이름표가 사용했던 표기를 제외한다.
- `routes`의 화면 역할, 학습 요청, 검증 기준과 사진 예측, `designation`의 미리보기·요약·학습 기록, `classification_assessment.read`, `evaluation_charts._classification`, `report_tables.model_rows`는 각각 화면에 표시할 역할, 학습 또는 평가 당시 모델의 클래스, 저장된 평가의 행을 대조한다. `training_options`의 비교·점수 계산은 평가 당시와 현재 이름을 섞지 않는다.
- `missed_evidence`의 판독 범위와 불량 확인, 학습 포함 여부, 오판정 종류와 놓친 불량 보존은 이름과 별개로 불량 기록을 확인한다. `label_requests`의 양품 여부와 변경 전후 비교도 같은 절차를 거친다. `automatic_training.candidates`, `enhancement_audit.cohort`, `synthetic_previews._normal_classes`, `routing_forecast.labelled_defects`는 불량 기록이 있는 사진을 양품 예로 세지 않는다. `test_good_label_readers_2026_12_24.py`가 함수 단위 목록과 설정만 전달하는 실수를 따로 검사한다.
- 저장 결과는 `stored_results`에서 구분해 읽는다. 재평가 대기 중에 다시 확인하는 행도 같다. 평가표는 `current_basis → freeze_policy`, 예상 처리량과 진행 목록은 `model_rows`와 현재 합격 조건, 첫 화면은 `home_summary`, 후보 찾기는 `_candidate_view`와 `training_options.compare`를 거친다. 여러 프로젝트나 모델을 함께 보여 주는 화면은 `missed_evidence.or_unknown`으로 판독 불가만 분리한다. 기준과 사유를 읽는 `stored_values.py`는 수정하지 않았다.

## 자동 병합 대조

공통 조상 `665c57706`부터 양쪽이 변경했고 충돌 표시가 없던 파일은 67개다. 스크립트로 병합 결과 전체를 두 부모와 행 단위로 대조하고, 같은 함수나 인접한 줄에서 만나는 부분을 별도로 검토했다. 67개 모두를 처음부터 끝까지 직접 읽지는 않았다. 두 변경이 만나는 곳과 관련 함수는 직접 확인했다. `verdict.py`, `automatic_training.py`, `label_queue.py`, `ImportStates.tsx`, `reviewOpinion.ts`는 최종본 전체를 직접 읽었다.

- `backend/api/v2` 아래 `automatic_training.py`, `evaluation_charts.py`, `explanations.py`, `field_evidence.py`, `inspection_region.py`, `label_drafts.py`, `label_quality.py`, `label_queue.py`, `model_manifests.py`, `prelabel.py`, `report_cover.py`, `response_models.py`, `review_claims.py`, `search_jobs.py`, `smartlabel.py`, `verdict.py`
- `backend/assistant` 아래 `approval_values.py`, `runtime.py`
- `backend` 아래 `main.py`
- `backend/tests` 아래 `test_api_v2_detection.py`, `test_api_v2_reports.py`, `test_automatic_training.py`, `test_crosscheck_explain_2026_12_20.py`, `test_inspection_region.py`, `test_label_quality.py`, `test_missed_count_surfaces.py`, `test_missed_evidence.py`, `test_ocr_family.py`, `test_patch_classification.py`, `test_polish_safety.py`, `test_project_roles.py`, `test_v2_evaluation_charts.py`
- `docs/manual` 아래 `administrator.md`, `labelling-guide.md`
- `docs/rebuild` 아래 `api-v2.md`
- `web/e2e-http` 아래 `evaluation_charts_fixture.py`, `evaluation_fixture.py`, `journey.spec.ts`, `label-confirmation.spec.ts`
- `web/e2e-team` 아래 `label-correction.spec.ts`, `photo-work.spec.ts`
- `web/e2e` 아래 `review-steady.spec.ts`
- `web/src/api/http` 아래 `adapter.test.ts`, `mapping.ts`, `serverTypes.ts`
- `web/src/api` 아래 `projectAccess.ts`
- `web/src/assistant` 아래 `RunTimeline.test.ts`, `RunTimeline.tsx`
- `web/src/domain` 아래 `dataset.test.ts`, `inspection.ts`, `reviewOpinion.ts`
- `web/src` 아래 `manualPhrases.test.ts`, `messages.evidence.ts`, `messages.operation.ts`, `messages.result2.ts`, `messages.ts`
- `web/src/screens` 아래 `StartScreen.tsx`
- `web/src/screens/access` 아래 `ProjectRoute.tsx`, `ProjectSettings.tsx`, `ReviewAssignment.tsx`, `TodayQueue.tsx`
- `web/src/screens/data` 아래 `ImportStates.tsx`
- `web/src/screens/reading` 아래 `ReadingResult.tsx`
- `web/src/screens/result` 아래 `AnomalyReview.tsx`, `ResultScreen.tsx`, `SegmentationReview.tsx`
- `web/src/styles` 아래 `result.css`

특히 `main.py`의 복구 순서, `label_quality.py`와 `review_queue.py`의 작업 종류, `model_manifests.py`의 재평가 원본 보존, `ReviewAssignment.tsx`의 확인 대기 시간, 영역·검출 결과 화면의 부분 집계 표시를 대조했다. `review_claims.py`에 자동 병합된 부분은 이름표가 없는 과거 사진의 작업 종류 전달이다. 두 사람이 서로의 판정을 볼 수 있는 범위나 결정 권한은 수정하지 않았다.

## 다음 병합에서 확인할 것

- `rc-explain-1`은 설명과 평가 자료의 행·집계가 맞는지, 재평가 이력과 지정 경고가 손상된 결과를 알 수 없음으로 표시하는지 확인한다. `fx-evalinput-1`은 요청 형식과 오류 응답, `fx-evalsplit-1`은 분할 자료와 양품 예에서 놓친 불량을 빼는 조건을 유지한다.
- `rc-drift-1`은 가린 영역과 변경 감시의 순서 및 운영 모델 시험을 대조한다. `lk-series-1`의 배포 잠금도 검사와 한 장이 함께 거치는 마지막 합격 검사에서 묻는다.
- `rc-astra-1`을 합치기 전에는 배포하지 않는다. `sensitive_target`에서 이름표 확인 요청을 판별하는 `decides_label_request`가 `require_own_screen`보다 앞서야 한다. `_patch_project`에서 기존 이름을 확인하기 전에 `refuse_good_class`와 확인한 불량 수 검증을 남긴다. 도우미의 별도 화면 요구, 대량 변경 확인과 AD-6·AD-9 예상 실패를 재검토한다.
- `ft-resultcounts-1`, `fx-papers-1`은 일부만 남은 결과의 분모·재검·놓친 불량과 출력물 표기를 맞춘다. `ft-upgradecmp-1`과 뒤의 운영 변경은 지정 시점의 비교 가능 여부와 읽을 수 없는 후보·현재 모델을 각각 구분한다.
- `fx-stagepages-1`은 확대 시 실제로 본 범위와 배율, 원본을 기다리는 경우, 확인 버튼과 단축키의 동작을 함께 확인한다.
- R325의 모델 설명 파일 내부 형식 검증과 과거의 잘못 저장된 `missed: false`를 다시 판단하는 일, R306의 라인 읽기 횟수 전반은 별도 범위다.

## 화면과 판독 기준이 만나는 곳

- `245bb8b77`에서 축소 안내를 읽는 시간과 양품 변경 확인 대기를 공동 작업본의 1초에 맞춰 시험한다. 단축키로 저장한 획은 확인으로 세지 않으므로, 질문에 답하지 않고 확인하려는 시험은 ‘사진 확인 완료’를 직접 누른다. 빈 마스크에서 ‘답을 기다리기’를 누르면 저장된 결과의 확인 여부를 보고 ‘불량 없음’ 안내와 다음 장 이동을 막는다. `second-label-answers.spec.ts`에 빈 마스크의 실제 저장 상태까지 묻는 항목을 넣었다.
- `42ed124d4`에서 읽을 수 없는 모델의 오늘 화면도 열어 본다. 팀 환경에서 학습이 실패하거나 멈추면 기다리는 시간을 다 쓸 필요 없이 종료 상태와 오류 종류를 알 수 있게 시험을 고쳤다.
- `f8c515a41`에서 검출 후보의 학습 결과가 손상됐을 때 탐색 화면이 이전 집계의 과검출 0을 그대로 내놓지 않도록 했다. `test_search_does_not_keep_a_zero_from_an_unreadable_detector`에서 온전한 저장 파일을 읽고 같은 파일을 잘라 다시 읽는다. 응답에서만 집계를 비우고 원본 후보 행은 바꾸지 않는다.

## 실행 기록

전체 백엔드 묶음은 실행하지 않았다. 통합할 때 한 번 실행할 범위다. 최초 개발 서버 명령에서 분산 실행 옵션 `-n`을 사용할 수 없어 시험을 시작하지 못했다. 뒤의 실행은 한 번에 최대 네 프로세스에서 시험 파일을 나눴다.

### 웹과 브라우저

- mvg web 51925047147 (`2b2c15a53`) 형식 검사·타입 검사·빌드 실패, 단위 시험 2,689 통과, 1 실패. `src/screens/access/LimitedRuns.test.tsx`와 `src/screens/access/waitingRun.test.tsx`는 브라우저 문서가 없는 환경에서 불러오지 못했다. 실패한 항목은 `src/api/http/adapter.test.ts > HTTP 어댑터: 프로젝트 관리와 양품 이름표 > 확인을 기다리는 사진이 있어 거절되면 두 장수를 나누어 알리고, 확인한 장수를 함께 보낸다`다. JSX 닫힘, 화면 밖에서의 문서 참조, 양품 변경 시 보내는 설정 번호와 놓친 장수, 쓰지 않는 이름을 바로잡았다.
- mvg web 51925404574 (`de57ae753`) 단위 시험 291개 파일 2,702 통과, 실패·건너뜀 0. 박스 편집의 되돌리기에서 사진 전체와 박스 배열을 비교해 타입 검사와 빌드가 실패했고, 7개 파일의 서식 검사도 실패했다. 박스 배열만 대조하도록 `51773a198`에서 고쳤다.
- mvg team 51926208045 (`51773a198`) `class-board`, `good-label`, `label-confirmation`, `label-correction`, `label-quality`, `photo-work`, `second-label`, `second-label-answers`, `second-label-marks`, `team-start`에서 63 통과, 6 실패, 오류·건너뜀·예상 실패 0. 양품 변경 대기 1건, 서버에서 마스크 학습이 실패한 뒤 600초를 기다린 1건, 축소 안내와 저장·확인의 구분 때문에 질문 창이 열리지 않은 4건이었다.

- `good-label.spec.ts :: 잘못 고른 양품 이름표를 바로잡으면 놓친 불량의 수를 확인하고, 기록은 남는다`
- `label-correction.spec.ts :: 마스크 고치기 요청: 다른 사람이 편집기에서 고쳐 확정하고, 그전까지 다시 평가는 원래 표시를 쓴다`
- `second-label-answers.spec.ts :: 질문과 답 1366×768: 답을 기다리는 사진은 묻고 확인하며, 답은 물은 사람의 오늘과 사진에 보인다`
- `second-label-answers.spec.ts :: 질문과 답 1366×768 영역: 저장하면서 묻고, 담당자는 표시한 자리를 알아볼 크기로 본다`
- `second-label-answers.spec.ts :: 질문과 답 1920×1080: 답을 기다리는 사진은 묻고 확인하며, 답은 물은 사람의 오늘과 사진에 보인다`
- `second-label-answers.spec.ts :: 질문과 답 1920×1080 영역: 저장하면서 묻고, 담당자는 표시한 자리를 알아볼 크기로 본다`

### 사진 이동을 호출하는 나머지 경로

`store.move_photo`와 `moves.apply`는 실제로 파일을 옮기기 전에 호출하는 쪽이 분류 이름을 검사한다. `routes`에서 한 장과 여러 장은 새 이름일 때 `label_names.add`를 거치며, `_photo_reindex`와 `photo_work`도 새 이름을 먼저 묻는다. 그 밖에 `label_quality`는 이름을 떼기만 하고, `label_requests`는 이미 있는 종류인지 다시 검사해 사라진 종류는 409로 멈춘다. `_anomaly_patch`는 양품과 불량 두 역할 및 미지정만 허용한다. 이름표를 새로 만드는 호출은 더 없었다.

- mvg team 51931246450 (`f8c515a41`) `good-label`, `label-correction`, `second-label-answers`에서 10 통과, 1 실패, 오류·건너뜀·예상 실패 0. 실패한 항목은 `label-correction.spec.ts :: 마스크 고치기 요청: 다른 사람이 편집기에서 고쳐 확정하고, 그전까지 다시 평가는 원래 표시를 쓴다`로, 학습 코드가 검증에서 불량을 가려내지 못한 모델을 남기지 않았다(`nothing_learned`). 시험용 마스크 학습 자료에서 긁힘이 보이는 예를 8장부터 24장으로, 양품을 8장부터 16장으로 늘렸다. 고쳐야 할 표시가 있는 예 16장은 유지하고 학습 횟수는 2회에서 12회로 늘렸다. 검출 시험과 제품의 학습·검증 기준은 그대로다.

### 두 쪽의 시험을 함께 실행한 뒤 보완한 점

- mvg pytest 51929579304 (`1a4a7b7c7`)에서 18개 파일 300 통과, 103 실패, 오류·건너뜀·예상 실패 0. 전체 실패 이름은 아래에 있다. 72건은 없어진 함수 호출이었다. `e5dcef894`에서 한 장도 검사와 같은 `model_answer`를 읽게 하고 이상 탐지는 고정한 모델 파일을 `stored_results`로 확인한다. 모의 추론도 고정한 모델을 인자로 받는다.
- `4d561e92f`는 가져온 보류 사진을 모의 학습에서 빼고 확인 번호의 기본값과 평가의 정답을 넣었다. 검색·이상 탐지의 설치 여부는 현행 함수에서 시험하고 보고서의 ‘평가 사진의 재검’을 묻는다.
- `e29f64398`은 다른 표기의 옛 이름을 거절한 뒤 과거 상태를 직접 만들어 읽는다. 제외한 사진에만 남은 이름이 현재의 양품과 같은 글자로 보이면 복원은 409로 멈추고 원본은 제외 목록에 남는다. 두 모델 클래스가 이미 모두 양품 이름인 채 이름만 다시 바꿀 때는 클래스 집합이 달라지지 않아 새 전환으로 세지 않는다. 운영 기준이 바뀌면 이전 합격 기준으로 처리량을 예측하지 않으며 놓친 불량 기록은 별도로 계속 확인한다.
- `c6e72eb4b`에서 정책을 읽기 전에 학습한 양품 클래스가 맞는지 확인한다. 정책을 열어 두고 신뢰도를 0.99와 1로 바꾸는 `test_an_open_policy_cannot_override_the_wrong_recorded_class`로 합격을 허용하지 않는지와 그 이유를 확인한다.

- mvg pytest 51931987341 (`c6e72eb4b`), 같은 18개 파일에 검출 후보 한 사례 추가, 389 통과, 17 실패, 오류·건너뜀·예상 실패 0. 이번 배포에서 라인에는 합격을 내보내지 않는다. 배포 설정을 둔 채 내부 합격 경로를 시험한 것이 일부 차이의 원인이었다. `fcaef6283`부터 내부 판정 대조에만 기존 시험 설정 `line_passes`를 쓴다. 제품의 차단은 그대로다. 가린 검사 영역과 변화 감지가 겹칠 때 검사·한 장·라인은 가린 영역을 먼저 알려야 한다. 양품 이름표를 정하지 않은 예전 프로젝트의 한 장도 이제 다른 검사와 같이 재검을 돌려준다.
- mvg team 51933606517 (`4416cfaa1`) 1 통과, 1 오류, 실패·건너뜀·예상 실패 0. `label-correction.spec.ts :: 마스크 고치기 요청: 다른 사람이 편집기에서 고쳐 확정하고, 그전까지 다시 평가는 원래 표시를 쓴다`에서 학습은 끝났으나 시험 사진 중 필요한 오판정 항목을 찾지 못했다. 합성 자료의 같은 사진이 양품과 표시한 사진에 반복돼 한 몫으로 묶일 수 있었다. `53723a9c6`에서 배경도 달리하고 양품을 32장으로 늘린 뒤 같은 조건을 다시 물었다.
- mvg pytest 51934404558 (`fcaef6283`) 132 통과, 2 실패, 오류·건너뜀·예상 실패 0. 영역 분할과 이상 탐지 모의 모델에는 파일이 없었다. 같은 상태에서 검사와 라인은 재검인데 한 장이 합격이었다. `81298c13d`는 파일을 확인할 수 없을 때도 공통 `hold_pass`로 보낸다. `test_even_a_network_answer_is_not_a_pass_without_a_model_identity`가 파일 없는 경우를 확인한다. 합격 대조 시험의 모의 모델에는 파일을 넣었다.
- mvg team 51935242644 (`53723a9c6`) `label-correction.spec.ts` 2 통과, 실패·오류·건너뜀·예상 실패 0.
- `cd2a08401`에서는 양품 변경 요청을 확인한 뒤 새 평가가 저장되면 409로 다시 묻는다는 점을 시험한다. 확인할 때 보인 모델 목록이 달라졌기 때문이다. `test_good_label_change_waits_for_nobody_2026_12_24.py`에서 읽는 동안 다른 사람이 이름을 바꾸거나 사진을 옮기는 경우도 확인한다. `test_good_label_waiting_2026_12_24.py`에서는 운영 기준 변경 이력과 놓친 불량 확인 이력이 나란히 남아도 해당 확인 건수를 검사한다.

### 변경 이력이 없던 때 제외한 사진의 복원 (R403)

`9a7a52897`에서 복원할 때만 양품의 이전 이름과 변경 이력으로 소유자를 가린다. 제외한 사진과 그 사진을 설명하는 평가·모델·제안에서 이름을 찾았다는 사실만으로 다른 이름표의 것이라고 보지 않는다. 새 이름 입력, 가져오기, 보드 이동, 다시 색인에는 이 예외가 없다.

- `test_a_deletion_before_the_log_loses_no_excluded_photos`는 양품 이름을 바꾼 다음 불량 사진 두 장을 제외하고 불량 이름표를 지운다. 삭제 이력이 없어도 200과 `labelsAdded`를 받고 두 사진이 원래 불량으로 돌아온다. 양품과 그 옛 이름은 그대로이며 합격이 열리지 않는다. 같은 이름을 새로 만드는 요청은 거절된다.
- `test_detection_states_and_restore_with_a_removed_class`는 검출 종류 한 개에 대해 이력 유무를 모두 확인한다.
- `test_excluded_photos_cannot_restore_a_defect_under_a_good_alias`와 `test_an_excluded_photo_of_a_deleted_twin_does_not_return_as_a_good_one`은 양품의 옛 이름과 양품처럼 보이는 다른 이름으로 각각 복원할 수 없는 경우다. 409와 제외 목록을 확인한다. 안내문은 충돌한 이름과 사진이 남은 곳을 명시한다. 이 상태를 풀 수 없는 폴더 이름 변경이나 다시 색인을 권하지 않는다.

## 이름 변경 이력을 한 요청에서 한 번만 읽었을 때

개발 서버 mvr에서 `898c82fd2`로 임시 시험 2개를 실행해 모두 통과했다. 시작 부하 12.31, 측정 중 1분 부하 10.70–11.72였다. 사진 56장이 있는 같은 조건으로 길이별 각 요청을 8회 실행해 첫 요청을 뺀 7회의 중앙값을 밀리초로 적었다. ‘전’은 같은 코드에서 `label_names.one_reading`만 끈 경우다. 실제 브라우저 그리기 시간은 포함하지 않는다.

|이력 수|프로젝트 전 → 후|결과 전 → 후|시작 전 → 후|라인 전 → 후|
|---:|---:|---:|---:|---:|
|0|9.70 → 10.88|11.61 → 10.66|11.49 → 10.09|218.70 → 260.96|
|200|26.63 → 11.89|27.93 → 12.62|23.80 → 12.35|238.15 → 263.54|
|1,000|345.02 → 38.55|344.89 → 35.28|259.06 → 33.66|665.80 → 261.63|

1,000건에서는 네 요청 모두 빨라졌다. 이력이 없을 때의 프로젝트와 이력이 0·200건일 때의 라인은 이번 측정에서 더 오래 걸렸다. 공유 서버에서 한 차례씩 비교했으므로 이 차이를 항상 재현되는 비용이라고 단정할 수 없다.

## 다섯 가지 과거 상태에서 같은 사진을 판정한 결과

`test_names_of_deleted_labels_2026_12_25.py`의 `site`는 합격을 기대하는 시험용 모델에 학습 당시 양품 클래스와 합격선 0.9를 기록한다. `test_ended_name_of_the_good_label_2026_12_26.py`와 `test_single_photo_door_2026_12_25.py`도 이 모델을 쓴다. 합격선이 없는 모델은 아래 3번에서 따로 확인한다.

`test_join_secondlabel_2026_12_26.py`에서 매번 새로 만든 사진 100장을 올린 뒤 100번 직접 불량으로 확정한다. 판정 기준은 제품 값을 사용한다. 실제 학습 대신 시험용 모델 응답을 고정했다. 올리기, 폴더, 실시간, 운영 라인, 모델 번호 라인, 한 장 여섯 곳을 대조한다. 배포용 라인의 별도 차단은 이 대조에서만 시험 설정으로 해제한다.

|경로|대조한 내용과 막은 조건|
|---|---|
|1a, 1b|양품의 이전 이름 Fine과 대문자로 적은 FINE을 다른 이름표에서 썼다. 확인한 100장이 인정돼 진짜 양품은 여섯 곳 모두 합격한다. 불량 이름을 바꾼 뒤에도 그 옛 이름은 여섯 곳 모두 불합격이다. 양품의 옛 이름과 다른 이름표가 쓴 표기를 읽을 때 거른다.|
|2|현재 양품과 옛 이름이 서로 다른 두 모델 클래스다. 지금은 거절될 이름 변경을 과거 자료에 직접 반영했다. R368로 100장을 인정하지 않고 양품 후보와 균열 모두 재검한다.|
|3|이름으로 찾은 클래스는 하나지만 학습 기록에 합격 기준이 없다. R373으로 100장을 인정하지 않고 양품 후보는 재검, 균열은 불합격이다.|
|4|이름 표기가 다른 양품을 100장이 인정된 상태에서 지우고 같은 이름을 새로 만든다. R370으로 지우기 전에 역할을 확인한다. 양품이 없어서 라인 두 곳은 재검하고 네 곳은 분류만 한다.|

## 추가 실행과 수정

- 개발 서버 mvr `2b2c15a53`, 부하 9.36에서 처음 30개 파일을 함께 실행했다. 779 통과, 118 실패, 44 예상 실패, 건너뜀·오류 0. 실패한 파일들을 아래와 같이 다시 실행했다.
- 개발 서버 mvr `9a7a52897`, 부하 7.42에서 앱 정리 기능을 끄고 199 통과, 5 실패, 오류·건너뜀·예상 실패 0. 복원 관련 두 묶음은 60건과 12건 모두 통과했다. 나머지 두 묶음에서 양품을 바꾸는 동안의 시험 3건과 확인 기록 및 학습 후보 시험 2건이 실패했다. 그중 네 건은 `cd2a08401`에서 시험을 고쳤다. `22014baaa`에서는 이름을 바꾸기 직전에 변경 후 이름 목록을 만들 때 사진에만 남은 이름까지 같이 바꾸었다. 보관한 평가를 대조할 때 이전 이름이 아직 다른 이름표에 남은 것으로 보여 저장 중에 다시 읽던 문제다. `test_the_reading_holds_neither_the_project_nor_the_catalogue`의 rename과 rename photos only에서 잠금 밖의 대조 한 번인지 확인한다.
- mvg web 51936075917 (`cd2a08401`) 타입, 린트, 단위 시험, 빌드 통과. 실행 도구가 성공한 단위 시험 건수는 출력하지 않았다.

### 메모 (c)와 추가로 확인한 호출 위치

마지막으로 `get("normal_aliases")`, `normal_names(`, `project_normal_classes(`를 백엔드에서 찾아 정의와 시험을 빼고 다음과 같이 대조했다. 위에서 설명한 곳도 함수 단위로 다시 적는다.

- `store.renamed_aliases`는 이름 변경 전에 볼 목록과 저장할 목록을 같은 규칙으로 만든다. `set_normal_label`과 `label_taken`은 원문에서 역할과 이전 이름을 정리한다. `label_names.good_aliases`, `names_of`, `of_others`, `others`, `theirs`는 소유권을 가리는 곳이다. `routes._import`는 남아 있는 옛 이름도 모두 막기 위해 원문을 읽는다.
- `routes._policy_revision`은 설정 비교, `_project_view`는 표시할 이름, `_reevaluate`는 재평가할 현재 상태를 담는다. `_training_request`는 학습할 사진의 역할, `_validation_policy`는 평가 당시 역할, `_predict_from`은 한 장을 판정할 클래스와 정책을 확인한다.
- `designation._preview_photo_counts`, `classification_training`, `summarize`, `classification_assessment.read`, `evaluation_charts._classification`, `report_tables.model_rows`는 모델이 가진 클래스별로 기록한 결과를 읽는다. `_end_taken_names`는 시작할 때 소유 관계를 바로잡는다.
- `inspection._classification_roles`, `crossed_good_classes`는 과거와 현재의 클래스 집합을 구분한다. `inspection_region._normal_changed`, `check_approval`, `evaluation_answers`는 양품 변경 여부, 적용할 승인, 평가의 실제 불량 표시를 확인한다. `packages.metadata`, `acceleration._normal`, `calibration.proposal`, `label_queue.Model`은 모델 클래스의 역할을 묻고 `verdict.project_normal_classes`가 다른 이름표의 표기를 제외한다.
- `missed_evidence._good_names`와 `require_all_read`는 판독 범위를 가리고 `_found`, `keep_misses`, `mistake_kinds`, `shows_defect`, `trainable`은 기록한 불량과 정답을 함께 본다. `label_requests._changes_between`, `is_good`은 불량 확인 요청을 적용할 때 같은 기록을 본다.
- `training_options._model_good_classes`, `classification_comparison`, `compare`는 비교하는 모델별로 그 시점의 클래스를 대조한다. `automatic_training.candidates`, `enhancement_audit.cohort`, `synthetic_previews._normal_classes`, `routing_forecast.labelled_defects`는 학습·처리량을 계산할 때 이력이 있는 불량 사진을 따로 센다.

- `designation._upgrade_normal_label`, `store.ask_for_good_label`은 처음 지정하거나 다시 선택할 때 옛 이름 목록을 비운다. `store.rename_label`과 `routes._rename_label`은 변경 전후를 대조한다. `designation.reviewed_criterion`과 `approval_revision.scope`는 검토한 기준을 구별한다. `model_manifests.freeze`는 학습 입력을 보존한다. `missed_evidence.present_name`은 이미 불량으로 기록한 이름을 찾을 때 양품 별칭을 지운 사본을 전달한다. `upgrade_changes`는 항목의 표시 이름만 정한다.

### 개발 서버에서 직접 본 화면

처음에는 브라우저 의존성이 설치되지 않아 시작하지 못했고, 이어 임시 폴더가 설치 경로 안에 있어 검사 폴더 확인에서 멈췄다. 개발 서버에서 mvr로 웹 의존성을 설치하고 개발 폴더 안에 설치 경로와 겹치지 않는 시험 전용 임시 폴더를 두었다. 실제 백엔드와 합성 사진을 사용했다.

- mvr 부하 6.24, 6 통과, 4 실패. 제목은 `읽을 수 없는 평가는 놓친 불량 0장으로 보이지 않는다 (1366)`, `읽을 수 없는 평가는 놓친 불량 0장으로 보이지 않는다 (1920)`, `이상 탐지의 읽을 수 없는 평가는 읽은 사진만 센 수로 표시한다 (1366)`, `이상 탐지의 읽을 수 없는 평가는 읽은 사진만 센 수로 표시한다 (1920)`이다. 부하 4.20에서 1366의 두 항목을 따로 추적해 같은 두 실패를 확인했다. 검사 영역 확인이 끝난 뒤 자리를 유지하는 숨김 문장이 남아 있었다. 화면과 접근성 트리에서 모두 숨긴 문장이다. `9304deaf0`에서 화면에 보이는 대기 문장을 모두 검사하도록 고쳤다.
- 보드에서는 앞서 다른 사람이 바꾼 이름이 칸에는 보였지만 양품 이름표에는 ‘지정 안 함’이 보였다. `378aa8a19`에서 이동이 거절되면 프로젝트와 사진 목록을 함께 다시 읽고 선택란도 검사한다.
- mvr 부하 3.94, 두 크기에서 각 5건, 10 통과, 실패·오류·건너뜀 0. 1366×768과 1920×1080 원본 크기로 아래 다섯 화면을 보았다. 저장소에 그림을 넣지 않았다.
- 이름표 목록은 입력값과 저장·취소를 가리지 않고 거절한 이름과 이유를 읽을 수 있다. 작은 화면에서 알림이 자동 점검 설명 일부를 잠시 가린다. 가져오기는 실패한 한 장과 이전 이름 ‘균열’, 바꿀 이름 ‘금’을 모두 안내하고 다른 폴더를 고를 수 있다.
- 보드에서는 새 양품 이름 ‘정상’이 녹색 칸과 선택란에 일치한다. 이름표가 없던 3장 중 선택한 2장은 그대로 남고 거절 문구와 이동 단추가 동시에 보인다. 작은 화면은 사진 위치로 스크롤해 제목 윗부분이 가려졌다.
- 결과는 위에 판독 불가 안내가 있고 읽을 수 있는 검증 사진 2장 중 정답 1장과 오판정 표가 일치한다. 놓친 불량 총수는 알 수 없다고 명시한다. 시작 화면에서는 나머지 프로젝트와 함께 해당 프로젝트를 이어갈 수 있다. 목록에 잘못된 0장 표시는 없다.

### 저장 결과·평가·도우미와 재실행

- 개발 서버 mvr `378aa8a19`, 부하 2.79에서 37개 파일 2,600 통과, 30 실패, 4 건너뜀, 1 예상 실패, 오류 0. 선택 설치 항목인 문자 인식 가중치·학습 환경으로 3건, 직접 선택한 그래픽 장치와 학습 환경이 필요한 영역 분할 1건을 건너뛰었다. 기존 예상 실패는 `test_api_v2.py::test_estimate_after_done_before_the_ledger_commits`다. 다섯 과거 상태와 도우미 도구 공개·쓰기 값 시험은 모두 통과했다.
- 손상된 평가가 있는 모델을 지정하는 시험 18건은 파일에 평가 외의 가중치가 없어서 운영 모델로 등록하지 못했다. `5a4cb5953`에서 시험용 모델 파일을 넣었고, 신원을 모르는 모델에 대한 시험은 그 파일을 없애서 확인한다. 링크를 따라간 평가를 보여 주는 것과, 링크가 있는 모델 폴더에서 판정을 시작하는 것은 구별한다. 한 장도 판정 전 모델 파일 고정을 거쳐 네 종류 모두 링크가 있는 모델에 502를 돌려준다. `test_a_result_file_that_is_a_link`에서 링크를 바꾼 뒤 손상 감지는 그대로 확인한다.
- `7f71daf7d`에서 검사 영역 시험에 모델 파일과 재평가 기록의 식별자·시점·분모 등을 넣어 다른 양품, 놓친 불량, 판독 불가를 구분했다. `f36682b17`에서는 현재 검사 영역 설정을 읽을 때 생긴 오류도 한 장 판정이 재검으로 답하게 했다. 보고서의 이전 ‘현재 재검’은 공동 작업본의 ‘확인 대기’로 같은 1장을 확인한다. `e8ac7879d`에서 학습 후보 평가의 행에 실제 정답을 넣어 놓친 불량도 함께 세도록 시험했다.
- 개발 서버 mvr `e8ac7879d`, 부하 15.97에서 앱 정리 기능을 끄고 위 30건과 동시 변경·양품 지정 6건을 실행했다. 34 통과, 2 실패, 오류·건너뜀·예상 실패 0. 한 장의 재검 사유가 운영 모델 파일 변경으로 구체화된 점과 라인의 중복 판독이 남았다. mvr 부하 20.61에서 뒤의 한 건을 판독 위치를 기록하며 다시 실행해 1 실패, 그 밖에 0이었다.
- `cf0b35925`에서 한 장의 변경 사유는 `model_files_changed`로 확인했다. 라인에서는 판정용으로 고정한 평가를 읽은 뒤 저장 직전에 지금의 파일을 또 읽었다. 이제 저장 시점에 목록·내용과 프로젝트 저장 번호가 같을 때에 한해 고정했던 판독 결과를 다시 쓴다. 반대 방향으로 디스크의 판독 결과를 고정 모델에 쓰지 않는다. 파일이 바뀌면 다시 읽는다.

### 조건을 하나씩 제거한 시험

개발 서버의 시험용 사본에서 각 항목의 실행 중에만 해당 함수를 바꾸고 끝나면 원복했다. mvr `7f71daf7d` 부하 15.98에서 36 실패, 4 통과, 오류·건너뜀·예상 실패 0이었다. 실패한 전체 항목은 아래에 모았다.

|뺀 조건|실패한 시험과 관찰한 차이|
|---|---|
|새 이름·이름 변경·폴더 가져오기·재색인·한 장과 여러 장 이동의 거절|`test_a_defect_label_that_takes_an_earlier_name_of_the_good_label_is_no_good_label` 12건에서 요청이 성공했다.|
|이름표 가져오기·기록한 불량 사본·복원·제안 채택의 거절|`test_exchange_refuses_an_earlier_name_before_it_becomes_a_defect` 6건, `test_new_copy_cannot_restore_a_recorded_defect_under_a_good_alias` 2건, `test_excluded_photos_cannot_restore_a_defect_under_a_good_alias`, `test_proposal_review`에서 409가 사라졌다.|
|읽을 때 옛 이름을 거르는 `good_aliases`|`test_a_label_on_photos_alone_does_not_change_the_live_policy`가 사진에만 남은 불량 이름을 양품으로 세어 실패했다.|
|시작할 때 이름을 끝내는 조치|`test_a_start_ends_the_name_in_the_list_and_in_the_log` 네 경우 모두 이전 이름이 남았다.|
|R368의 한 클래스 조건|`test_2_two_model_classes_have_good_names`는 모두 재검이어야 할 때 일부 판정이 불합격이 됐다.|
|R370의 삭제 전 역할 판독|`test_the_good_role_ends_with_its_label_in_every_spelling` 두 경우와 `test_4_the_role_is_gone_before_a_new_label_takes_the_name`에서 역할이 남았다.|
|R373의 학습 기록 대조|`test_3_a_single_class_but_no_pass_line`에서 무효여야 할 근거 100장을 인정했고 `test_an_open_policy_cannot_override_the_wrong_recorded_class` 두 경우에 보류 사유가 사라졌다.|
|이력의 요청 단위 보관|`test_the_log_is_read_once_per_question_and_again_after_a_change`와 `test_a_project_page_reads_the_rename_log_once`에서 같은 이력을 여러 번 읽었다.|

`of_others`만 제거했을 때 조합형과 분해형 표기 네 경우는 여전히 통과했다. 이들은 이미 `role_key`가 구분하는 글자다. 대소문자만 다른 표기가 있는 과거 이력과 고정한 기준을 `199ba38d6`에 추가했다. mvr 부하 20.39에서 `of_others`를 빼면 `test_a_former_defect_spelling_is_not_the_good_class_in_a_live_or_frozen_policy`가 실패했다. 1 실패, 그 밖에 0이었다.

### 나머지 브라우저 시험

- mvg assistant 51941058595 (`cf0b35925`) 46 통과, 실패·오류·건너뜀·예상 실패 0.
- mvg http 51936551527 (`cd2a08401`), `label-names`, `evaluation-figures`, `good-label-unread`, `setting-criteria`, `operation`, `training`, `journey`, `label-confirmation`, `start-rows`에서 50 통과, 7 실패, 1 건너뜀, 오류·예상 실패 0. 건너뛴 항목은 `journey.spec.ts`의 ‘이상 영역 찾기: 양품 학습, 시험, 기준 미리 보기와 기록된 자동 합격 예외 허용’이다. 실패한 첫 6건은 숨김 문장까지 센 경우다. 마지막 한 건은 서버에 별도 경고가 있을 때 운영 모델 안내가 상태 칸에도 나와 같은 글을 두 번 찾았다. `e4c1e6053`은 결과로 가는 단추가 있는 안내와 서버에서 받은 경고 개수를 따로 확인한다.

- evaluation-figures.spec.ts :: 읽을 수 없는 평가는 놓친 불량 0장으로 보이지 않는다 (1366)
- evaluation-figures.spec.ts :: 읽을 수 없는 평가는 놓친 불량 0장으로 보이지 않는다 (1920)
- evaluation-figures.spec.ts :: 이상 탐지의 읽을 수 없는 평가는 읽은 사진만 센 수로 표시한다 (1366)
- evaluation-figures.spec.ts :: 이상 탐지의 읽을 수 없는 평가는 읽은 사진만 센 수로 표시한다 (1920)
- evaluation-figures.spec.ts :: 검출의 읽을 수 없는 평가에는 초록 표시와 온전한 목록이 없다 (1366)
- evaluation-figures.spec.ts :: 검출의 읽을 수 없는 평가에는 초록 표시와 온전한 목록이 없다 (1920)
- operation.spec.ts :: 운영 모델: 지정하지 않으면 실시간 검사가 막히고, 경고를 보고 사유와 함께 지정하면 이력에 남는다

- mvg browser 51943255744 (`e4c1e6053`) `label-confirmation`, `label-quality`, `review-steady`, `project-access`, `operation`, `train`, `result-decision`, `result-notices` 79 통과, 실패·오류·건너뜀·예상 실패 0.
- mvr `e4c1e6053` 부하 13.73에서 위 HTTP 실패 7건과 `label-quality` 3건을 실행했다. 9 통과, 1 실패, 오류·건너뜀 0. ‘운영 모델: 지정하지 않으면 실시간 검사가 막히고, 경고를 보고 사유와 함께 지정하면 이력에 남는다’에서 지정과 이력을 확인한 뒤 CSV 내려받기가 취소됐다.

- mvr `b9733070e` 부하 14.10에서 내려받기에 쓸 임시 경로를 정리해 같은 운영 모델 시험을 다시 실행했다. CSV 내용 확인까지 1 통과, 실패·오류·건너뜀 0. 첫 취소의 원인은 확정하지 못했다.
- mvg web 51943789689 (`b9733070e`) 타입, 린트, 단위 시험, 빌드 모두 통과. 성공한 단위 시험 수는 실행 도구가 출력하지 않았다.

### 다시 실행한 백엔드 시험

- mvr `cf0b35925` 부하 23.58에서 446 통과, 1 실패, 오류·건너뜀·예상 실패 0. 원본 보존을 중단했다가 두 작업이 동시에 재개할 때 같은 사진을 두 번 복사할 수 있었다. `b9733070e`에서 같은 저장소의 복사와 기록을 한 묶음씩 마친 뒤 다음 작업이 읽게 했다. 다른 요청과 공유하는 프로젝트 잠금이나 쓰기 잠금을 잡고 복사하지 않는 점도 `test_refresh_copies_before_writing_and_can_resume`에서 확인한다.
- mvr `b9733070e` 부하 12.17에서 위 36건과 원본 복사 1건을 앱 정리 기능을 켜고 모두 다시 실행했다. 37 통과, 실패·오류·건너뜀·예상 실패 0.
- mvr `b9733070e` 부하 17.83에서 첫 실행 실패 118건과 위 37건에서 겹치는 4건을 한 번씩만 세어 151건을 `-p no:mv_free_apps`로 대조했다. 151 통과, 실패·오류·건너뜀·예상 실패 0. 이름표 가져오기 여섯 항목은 거절을 확인하는 이름으로 바뀌었다. 처음 실패한 이름은 부록에 그대로 남겼다. 같은 코드에서 정리 기능에 따라 결과가 달라진 사례를 찾지 못했다.
- mvr `b9733070e` 부하 26.47에서 `generate_api_types.py`, `generate_web_api_types.py`, `generate_assistant_coverage.py`를 각각 `--check`로 실행했다. 세 파일 모두 일치했다.
- mvr `b9733070e` 부하 22.80에서 공개 실행에서 빠지는 파일 11개를 실행했다. 33 통과, 3 예상 실패, 실패·오류·건너뜀 0.
- mvr `b9733070e` 부하 23.29에서 과거 상태 다섯 가지의 여섯 경로 판정과 예측·평가 시점, R403의 허용과 거절, 중단 후 원본 복사, 저장 결과의 변경 감지와 한 번 읽기를 다시 시험했다. 26 통과, 실패·오류·건너뜀·예상 실패 0. 항목은 아래 마지막 판정과 복원 대조에 있다.

공동 작업본과 비교해 기존의 엄격한 예상 실패 표시를 추가하거나 옮기거나 없애지 않았다. 첫 실행에 포함한 `test_one_verdict_at_every_exit.py`의 집계와 필터에 남은 27건도 그대로다. 예상 실패는 해결 건수에 넣지 않았다.

### 최종 코드에서 다시 잰 시간

라인이 저장 직전에 평가를 다시 확인하는 방식도 바뀌었다. 같은 임시 시험을 개발 서버 mvr `b9733070e`에서 다시 실행했다. 2 통과, 실패·오류·건너뜀 0. 시작 부하는 22.93, 측정 중 1분 부하는 21.74–22.44였다. 위와 같이 56장, 요청마다 처음 한 번을 뺀 일곱 번의 중앙값이다. 단위는 밀리초이며 왼쪽은 이력 공유를 끄고 오른쪽은 켰을 때다.

|이력 수|프로젝트 전 → 후|결과 전 → 후|시작 전 → 후|라인 전 → 후|
|---:|---:|---:|---:|---:|
|0|10.83 → 11.84|11.39 → 11.91|11.81 → 11.59|283.22 → 299.80|
|200|34.31 → 13.43|34.77 → 13.21|28.82 → 12.53|246.28 → 291.21|
|1,000|345.39 → 46.09|339.95 → 60.16|255.65 → 58.88|718.16 → 294.21|

이력이 1,000건일 때 네 요청 모두 빨라졌다. 프로젝트 한 번에 이력을 한 번만 해석해도 이력이 없는 프로젝트보다 시간이 더 든다. 라인에서 0건과 200건은 이번에도 공유를 켠 쪽이 더 오래 걸렸다. 이력 외의 파일 고정과 판정·저장 시간도 포함하므로 원인을 하나로 가려내지는 못했다.

### 마지막 웹 시험과 정리

- 개발 서버 mvr `b9733070e` 부하 21.78에서 웹 단위 시험을 최대 네 프로세스로 실행했다. 파일 291개, 2,702 통과, 실패·건너뜀·타입 오류 0.
- 개발 서버에서 시작한 시험 프로세스, 빌드와 브라우저, 시험용 웹 서버, 백엔드와 측정 명령이 모두 끝났다. 부하 22.41에서 작업 폴더와 화면 시험 전용 임시 폴더를 작업 위치로 쓴 프로세스를 조회해 조회용 셸과 파이썬만 남은 것을 확인했다. 별도로 종료할 프로세스는 없었다. `mvr --drop`으로 이 작업의 개발 서버 사본과 임시 폴더를 지웠다.
- 전체 백엔드 시험은 통합 후 실행할 몫으로 남겼다. 실제 생산 라인과 장치, 그래픽 장치 학습, 비공개 사진, 설치본 배포는 시험하지 않았다. 여섯 경로를 대조할 때 라인의 배포 차단을 시험에서만 풀었고 제품은 여전히 라인에 합격을 내보내지 않는다. 공개 실행 전체를 마지막 커밋에서 다시 돌리지는 않았다. 수정 후 재실행한 범위와 최초 실패한 항목을 구분해 적었다.
- 후속 병합 대상은 이번에 구현하지 않았다. 작업을 마칠 때까지 새로 합칠 공동 작업본이 지정되지 않았다. 새로 결정할 판정 규칙은 남지 않았다.

## 실행한 백엔드 파일

경로는 모두 `backend/tests/` 아래다. 한 항목만 골랐을 때에는 함수 이름까지 적었다.

### mvr 첫 실행

- `test_a_name_that_looks_like_the_good_label_2026_12_26.py`
- `test_assistant_good_label_2026_12_24.py`
- `test_drift_hold_paths.py`
- `test_earlier_good_name_by_a_photo_2026_12_26.py`
- `test_earlier_name_of_the_good_label_2026_12_26.py`
- `test_ended_name_of_the_good_label_2026_12_26.py`
- `test_every_page_answers_as_the_doors_2026_12_26.py`
- `test_good_label_change_waits_for_nobody_2026_12_24.py`
- `test_good_label_readers_2026_12_24.py`
- `test_good_label_unread_2026_12_25.py`
- `test_good_label_waiting_2026_12_24.py`
- `test_hold_reasons_across_paths.py`
- `test_join_labels_2026_12_26.py`
- `test_label_names_2026_12_25.py`
- `test_label_quality.py`
- `test_label_requests.py`
- `test_label_twins_2026_12_25.py`
- `test_line_answers_2026_12_22.py`
- `test_missed_evidence.py`
- `test_misses_before_good_label_2026_12_24.py`
- `test_model_without_the_good_class_2026_12_26.py`
- `test_names_of_deleted_labels_2026_12_25.py`
- `test_normal_label_revision.py`
- `test_normal_label_upgrade.py`
- `test_one_verdict_at_every_exit.py`
- `test_only_the_learned_good_class_passes_2026_12_26.py`
- `test_photo_hold_gap_2026_12_22.py`
- `test_same_name_2026_12_25.py`
- `test_segmentation_timing_session.py`
- `test_single_photo_door_2026_12_25.py`

### mvg 51929579304

- `test_a_good_role_without_its_label_ends_2026_12_26.py`
- `test_a_name_that_looks_like_the_good_label_2026_12_26.py`
- `test_api_v2_smartlabel.py`
- `test_earlier_good_name_by_a_photo_2026_12_26.py`
- `test_earlier_name_of_the_good_label_2026_12_26.py`
- `test_ended_name_of_the_good_label_2026_12_26.py`
- `test_every_page_answers_as_the_doors_2026_12_26.py`
- `test_good_label_readers_2026_12_24.py`
- `test_join_labels_2026_12_26.py`
- `test_join_secondlabel_2026_12_26.py`
- `test_label_names_2026_12_25.py`
- `test_label_twins_2026_12_25.py`
- `test_missed_evidence.py`
- `test_model_without_the_good_class_2026_12_26.py`
- `test_names_of_deleted_labels_2026_12_25.py`
- `test_only_the_learned_good_class_passes_2026_12_26.py`
- `test_single_photo_door_2026_12_25.py`
- `test_stored_misses_2026_12_24.py`

### mvg 51931987341 앞 묶음에 추가

- `test_v2_evaluation_charts.py::test_search_does_not_keep_a_zero_from_an_unreadable_detector`

### mvg 51934404558

- `test_ended_name_of_the_good_label_2026_12_26.py`
- `test_join_secondlabel_2026_12_26.py`
- `test_line_pass_not_released_2026_12_22.py`
- `test_model_without_the_good_class_2026_12_26.py::test_a_project_without_a_good_label_counts_its_good_classes_as_before`
- `test_names_of_deleted_labels_2026_12_25.py`
- `test_single_photo_door_2026_12_25.py`

### mvr 복원과 동시 변경

- `test_good_label_change_waits_for_nobody_2026_12_24.py`
- `test_good_label_waiting_2026_12_24.py`
- `test_hold_reasons_across_paths.py`
- `test_join_secondlabel_2026_12_26.py::test_excluded_photos_cannot_restore_a_defect_under_a_good_alias`
- `test_label_names_2026_12_25.py`
- `test_label_twins_2026_12_25.py`
- `test_same_name_2026_12_25.py`
- `test_single_photo_door_2026_12_25.py`
- `test_v2_photo_work.py`

### mvr 저장 결과·평가·도우미

- `test_a_good_role_without_its_label_ends_2026_12_26.py`
- `test_api_v2.py`
- `test_api_v2_detection.py`
- `test_api_v2_label_exchange.py`
- `test_api_v2_reports.py`
- `test_api_v2_segmentation.py`
- `test_api_v2_smartlabel.py`
- `test_assistant_tool_disclosure.py`
- `test_assistant_write_values.py`
- `test_automatic_training.py`
- `test_crosscheck_explain_2026_12_20.py`
- `test_crosscheck_labelask_2026_12_22.py`
- `test_damaged_results_pages_2026_12_25.py`
- `test_evaluation_sheet_basis.py`
- `test_held_out_replay_fallback.py`
- `test_home_retrain.py`
- `test_inspection_region.py`
- `test_join_secondlabel_2026_12_26.py`
- `test_line_pass_not_released_2026_12_22.py`
- `test_missed_count_surfaces.py`
- `test_ocr_family.py`
- `test_one_checked_reading_2026_12_25.py`
- `test_open_request_2026_12_24.py`
- `test_operating_model.py`
- `test_patch_classification.py`
- `test_polish_safety.py`
- `test_project_roles.py`
- `test_region_hidden.py`
- `test_result_agreement_2026_12_25.py`
- `test_review_firstuser_2026_12_19.py`
- `test_second_label_2026_12_24.py`
- `test_second_label_answers_2026_12_24.py`
- `test_stored_misses_2026_12_24.py`
- `test_unreadable_results_2026_12_25.py`
- `test_v2_evaluation_charts.py`
- `test_v2_model_manifests.py`
- `test_v2_training_options.py`

### mvr 다시 실행

- `test_a_name_that_looks_like_the_good_label_2026_12_26.py`
- `test_earlier_good_name_by_a_photo_2026_12_26.py`
- `test_ended_name_of_the_good_label_2026_12_26.py`
- `test_every_page_answers_as_the_doors_2026_12_26.py`
- `test_good_label_change_waits_for_nobody_2026_12_24.py`
- `test_good_label_readers_2026_12_24.py`
- `test_good_label_waiting_2026_12_24.py`
- `test_hold_reasons_across_paths.py`
- `test_join_labels_2026_12_26.py`
- `test_label_names_2026_12_25.py`
- `test_label_twins_2026_12_25.py`
- `test_missed_evidence.py`
- `test_model_without_the_good_class_2026_12_26.py`
- `test_names_of_deleted_labels_2026_12_25.py`
- `test_one_checked_reading_2026_12_25.py::test_a_changed_file_holds_the_pass_at_the_single_photo`
- `test_one_checked_reading_2026_12_25.py::test_a_file_changed_in_place_is_read_again`
- `test_one_checked_reading_2026_12_25.py::test_a_held_result_and_the_changed_folder_do_not_share_an_answer`
- `test_one_checked_reading_2026_12_25.py::test_a_line_request_asks_once_and_the_next_one_does_not_ask`
- `test_one_checked_reading_2026_12_25.py::test_a_result_file_that_is_a_link`
- `test_one_checked_reading_2026_12_25.py::test_the_single_photo_reads_the_record_once`
- `test_only_the_learned_good_class_passes_2026_12_26.py`
- `test_same_name_2026_12_25.py`
- `test_single_photo_door_2026_12_25.py`
- `test_v2_photo_work.py`

### mvr 공개 실행에서 제외한 파일

- `test_crosscheck_assistant_door_2026_12_25_names.py`
- `test_review_security_third_2026_12_22.py`
- `test_review_security_third_c_au_manual_a_2026_12_23.py`
- `test_review_security_third_c_au_manual_a_mounted_2026_12_23.py`
- `test_review_security_third_c_fx_verdictout_1_2026_12_23.py`
- `test_review_security_third_ft_adminops_1_2026_12_22.py`
- `test_review_security_third_fx_linehard_1_2026_12_22.py`
- `test_review_security_third_fx_verdictout_1_2026_12_22.py`
- `test_review_security_third_rc_guard_1_2026_12_22.py`
- `test_review_security_third_rc_line_1_2026_12_22.py`
- `test_review_security_third_rc_perf_1_2026_12_22.py`

### mvr 마지막 판정과 복원 대조

- `test_join_secondlabel_2026_12_26.py::test_2_two_model_classes_have_good_names`
- `test_join_secondlabel_2026_12_26.py::test_3_a_single_class_but_no_pass_line`
- `test_join_secondlabel_2026_12_26.py::test_4_the_role_is_gone_before_a_new_label_takes_the_name`
- `test_join_secondlabel_2026_12_26.py::test_a_defect_keeps_its_old_name_out_of_the_good_class`
- `test_join_secondlabel_2026_12_26.py::test_a_recorded_good_role_uses_the_names_of_then`
- `test_join_secondlabel_2026_12_26.py::test_excluded_photos_cannot_restore_a_defect_under_a_good_alias`
- `test_join_secondlabel_2026_12_26.py::test_the_forecast_counts_the_other_spelling_as_a_defect`
- `test_label_names_2026_12_25.py::test_a_deletion_before_the_log_loses_no_excluded_photos`
- `test_label_twins_2026_12_25.py::test_an_excluded_photo_of_a_deleted_twin_does_not_return_as_a_good_one`
- `test_missed_evidence.py::test_refresh_copies_before_writing_and_can_resume`
- `test_one_checked_reading_2026_12_25.py::test_a_changed_file_holds_the_pass_at_the_single_photo`
- `test_one_checked_reading_2026_12_25.py::test_a_file_changed_in_place_is_read_again`
- `test_one_checked_reading_2026_12_25.py::test_a_held_result_and_the_changed_folder_do_not_share_an_answer`
- `test_one_checked_reading_2026_12_25.py::test_a_line_request_asks_once_and_the_next_one_does_not_ask`
- `test_one_checked_reading_2026_12_25.py::test_the_single_photo_reads_the_record_once`
- `test_v2_photo_work.py::test_detection_states_and_restore_with_a_removed_class`

## 중간 실행의 실패와 오류 항목

같은 항목이 여러 번 실패했으면 뒤에 해당 실행을 함께 적었다. 일부 인자의 한글은 시험 도구가 출력한 그대로다. 의도적으로 조건을 뺀 시험은 별도 표시했다.

- `backend/tests/test_a_good_role_without_its_label_ends_2026_12_26.py::test_the_role_ends_with_the_write_that_takes_the_last_photo_of_an_unlisted_label[deleted]` — mvg 51929579304
- `backend/tests/test_a_good_role_without_its_label_ends_2026_12_26.py::test_the_role_ends_with_the_write_that_takes_the_last_photo_of_an_unlisted_label[moved_one_by_one]` — mvg 51929579304
- `backend/tests/test_a_good_role_without_its_label_ends_2026_12_26.py::test_the_role_ends_with_the_write_that_takes_the_last_photo_of_an_unlisted_label[read_again]` — mvg 51929579304
- `backend/tests/test_a_good_role_without_its_label_ends_2026_12_26.py::test_the_role_that_a_deletion_left_behind_ends_at_a_start` — mvg 51929579304
- `backend/tests/test_a_name_that_looks_like_the_good_label_2026_12_26.py::test_a_person_names_the_good_label_again` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_a_name_that_looks_like_the_good_label_2026_12_26.py::test_an_earlier_name_ends_when_a_defect_has_it_by_the_case_comparison[False]` — mvr 첫 실행
- `backend/tests/test_a_name_that_looks_like_the_good_label_2026_12_26.py::test_an_earlier_name_ends_when_a_defect_has_it_by_the_case_comparison[True]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_api_v2_smartlabel.py::test_proposal_review` — mvr 조건 제거
- `backend/tests/test_damaged_results_pages_2026_12_25.py::test_a_choice_beside_a_damaged_result_can_be_seen_and_made[job_result_harmed-anomaly-file]` — mvr 저장 결과·평가·도우미
- `backend/tests/test_damaged_results_pages_2026_12_25.py::test_a_choice_beside_a_damaged_result_can_be_seen_and_made[job_result_harmed-anomaly-number]` — mvr 저장 결과·평가·도우미
- `backend/tests/test_damaged_results_pages_2026_12_25.py::test_a_choice_beside_a_damaged_result_can_be_seen_and_made[job_result_harmed-anomaly-photos]` — mvr 저장 결과·평가·도우미
- `backend/tests/test_damaged_results_pages_2026_12_25.py::test_a_choice_beside_a_damaged_result_can_be_seen_and_made[job_result_harmed-segmentation-file]` — mvr 저장 결과·평가·도우미
- `backend/tests/test_damaged_results_pages_2026_12_25.py::test_a_choice_beside_a_damaged_result_can_be_seen_and_made[job_result_harmed-segmentation-number]` — mvr 저장 결과·평가·도우미
- `backend/tests/test_damaged_results_pages_2026_12_25.py::test_a_choice_beside_a_damaged_result_can_be_seen_and_made[job_result_harmed-segmentation-photos]` — mvr 저장 결과·평가·도우미
- `backend/tests/test_damaged_results_pages_2026_12_25.py::test_a_choice_beside_a_damaged_result_can_be_seen_and_made[job_result_whole-anomaly-file]` — mvr 저장 결과·평가·도우미
- `backend/tests/test_damaged_results_pages_2026_12_25.py::test_a_choice_beside_a_damaged_result_can_be_seen_and_made[job_result_whole-anomaly-number]` — mvr 저장 결과·평가·도우미
- `backend/tests/test_damaged_results_pages_2026_12_25.py::test_a_choice_beside_a_damaged_result_can_be_seen_and_made[job_result_whole-anomaly-photos]` — mvr 저장 결과·평가·도우미
- `backend/tests/test_damaged_results_pages_2026_12_25.py::test_a_choice_beside_a_damaged_result_can_be_seen_and_made[job_result_whole-segmentation-file]` — mvr 저장 결과·평가·도우미
- `backend/tests/test_damaged_results_pages_2026_12_25.py::test_a_choice_beside_a_damaged_result_can_be_seen_and_made[job_result_whole-segmentation-number]` — mvr 저장 결과·평가·도우미
- `backend/tests/test_damaged_results_pages_2026_12_25.py::test_a_choice_beside_a_damaged_result_can_be_seen_and_made[job_result_whole-segmentation-photos]` — mvr 저장 결과·평가·도우미
- `backend/tests/test_earlier_good_name_by_a_photo_2026_12_26.py::test_a_defect_label_that_takes_an_earlier_name_of_the_good_label_is_no_good_label[folder_read_again-FINE]` — mvr 조건 제거
- `backend/tests/test_earlier_good_name_by_a_photo_2026_12_26.py::test_a_defect_label_that_takes_an_earlier_name_of_the_good_label_is_no_good_label[folder_read_again-Fine]` — mvr 조건 제거
- `backend/tests/test_earlier_good_name_by_a_photo_2026_12_26.py::test_a_defect_label_that_takes_an_earlier_name_of_the_good_label_is_no_good_label[imported-FINE]` — mvr 조건 제거
- `backend/tests/test_earlier_good_name_by_a_photo_2026_12_26.py::test_a_defect_label_that_takes_an_earlier_name_of_the_good_label_is_no_good_label[imported-Fine]` — mvr 조건 제거
- `backend/tests/test_earlier_good_name_by_a_photo_2026_12_26.py::test_a_defect_label_that_takes_an_earlier_name_of_the_good_label_is_no_good_label[many_photos-FINE]` — mvr 조건 제거
- `backend/tests/test_earlier_good_name_by_a_photo_2026_12_26.py::test_a_defect_label_that_takes_an_earlier_name_of_the_good_label_is_no_good_label[many_photos-Fine]` — mvr 조건 제거
- `backend/tests/test_earlier_good_name_by_a_photo_2026_12_26.py::test_a_defect_label_that_takes_an_earlier_name_of_the_good_label_is_no_good_label[new_label-FINE]` — mvr 조건 제거
- `backend/tests/test_earlier_good_name_by_a_photo_2026_12_26.py::test_a_defect_label_that_takes_an_earlier_name_of_the_good_label_is_no_good_label[new_label-Fine]` — mvr 조건 제거
- `backend/tests/test_earlier_good_name_by_a_photo_2026_12_26.py::test_a_defect_label_that_takes_an_earlier_name_of_the_good_label_is_no_good_label[one_photo-FINE]` — mvr 조건 제거
- `backend/tests/test_earlier_good_name_by_a_photo_2026_12_26.py::test_a_defect_label_that_takes_an_earlier_name_of_the_good_label_is_no_good_label[one_photo-Fine]` — mvr 조건 제거
- `backend/tests/test_earlier_good_name_by_a_photo_2026_12_26.py::test_a_defect_label_that_takes_an_earlier_name_of_the_good_label_is_no_good_label[renamed-FINE]` — mvr 조건 제거
- `backend/tests/test_earlier_good_name_by_a_photo_2026_12_26.py::test_a_defect_label_that_takes_an_earlier_name_of_the_good_label_is_no_good_label[renamed-Fine]` — mvr 조건 제거
- `backend/tests/test_earlier_good_name_by_a_photo_2026_12_26.py::test_a_model_from_before_the_rename_passes_nothing_by_the_name_after_a_start` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_earlier_good_name_by_a_photo_2026_12_26.py::test_a_model_trained_after_the_start_passes_nothing_by_the_name[FINE]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_earlier_good_name_by_a_photo_2026_12_26.py::test_a_model_trained_after_the_start_passes_nothing_by_the_name[Fine]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_earlier_good_name_by_a_photo_2026_12_26.py::test_a_model_trained_in_that_state_passes_nothing_by_the_name_after_a_start[FINE-no record of its own]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_earlier_good_name_by_a_photo_2026_12_26.py::test_a_model_trained_in_that_state_passes_nothing_by_the_name_after_a_start[Fine-no record of its own]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_earlier_good_name_by_a_photo_2026_12_26.py::test_a_model_trained_in_that_state_passes_nothing_by_the_name_after_a_start[Fine-roles]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_earlier_good_name_by_a_photo_2026_12_26.py::test_the_defects_that_such_a_model_took_for_good_count_as_missed_after_a_start` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_earlier_good_name_by_a_photo_2026_12_26.py::test_the_good_role_ends_with_its_label_in_every_spelling[FINE]` — mvr 첫 실행, mvr 조건 제거
- `backend/tests/test_earlier_good_name_by_a_photo_2026_12_26.py::test_the_good_role_ends_with_its_label_in_every_spelling[Fine]` — mvr 첫 실행, mvr 조건 제거
- `backend/tests/test_ended_name_of_the_good_label_2026_12_26.py::test_a_project_page_reads_the_rename_log_once` — mvr 조건 제거
- `backend/tests/test_ended_name_of_the_good_label_2026_12_26.py::test_a_search_starts_after_the_good_label_was_renamed[search]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_ended_name_of_the_good_label_2026_12_26.py::test_a_search_starts_after_the_good_label_was_renamed[several candidates]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_ended_name_of_the_good_label_2026_12_26.py::test_a_start_ends_the_name_in_the_list_and_in_the_log[FINE-listed]` — mvr 조건 제거
- `backend/tests/test_ended_name_of_the_good_label_2026_12_26.py::test_a_start_ends_the_name_in_the_list_and_in_the_log[FINE-only on photos]` — mvr 첫 실행, mvr 조건 제거
- `backend/tests/test_ended_name_of_the_good_label_2026_12_26.py::test_a_start_ends_the_name_in_the_list_and_in_the_log[Fine-listed]` — mvr 조건 제거
- `backend/tests/test_ended_name_of_the_good_label_2026_12_26.py::test_a_start_ends_the_name_in_the_list_and_in_the_log[Fine-only on photos]` — mvr 첫 실행, mvr 조건 제거
- `backend/tests/test_ended_name_of_the_good_label_2026_12_26.py::test_the_evidence_of_before_opens_no_pass_for_the_name[delete-after the repair]` — mvr 첫 실행, mvg 51929579304, mvg 51931987341
- `backend/tests/test_ended_name_of_the_good_label_2026_12_26.py::test_the_evidence_of_before_opens_no_pass_for_the_name[delete-by the reading alone]` — mvr 첫 실행, mvg 51929579304, mvg 51931987341
- `backend/tests/test_ended_name_of_the_good_label_2026_12_26.py::test_the_evidence_of_before_opens_no_pass_for_the_name[rename-after the repair]` — mvr 첫 실행, mvg 51929579304, mvg 51931987341
- `backend/tests/test_ended_name_of_the_good_label_2026_12_26.py::test_the_evidence_of_before_opens_no_pass_for_the_name[rename-by the reading alone]` — mvr 첫 실행, mvg 51929579304, mvg 51931987341
- `backend/tests/test_every_page_answers_as_the_doors_2026_12_26.py::test_a_comparison_reads_the_labels_of_the_training[no record-two good classes]` — mvr 첫 실행
- `backend/tests/test_every_page_answers_as_the_doors_2026_12_26.py::test_a_comparison_reads_the_labels_of_the_training[pass line-two good classes]` — mvr 첫 실행
- `backend/tests/test_every_page_answers_as_the_doors_2026_12_26.py::test_a_model_of_an_earlier_format_is_known_by_the_classes_of_its_evaluation` — mvr 첫 실행
- `backend/tests/test_every_page_answers_as_the_doors_2026_12_26.py::test_a_new_evaluation_sends_every_photo_of_such_a_model_to_a_person[two good classes]` — mvr 첫 실행
- `backend/tests/test_every_page_answers_as_the_doors_2026_12_26.py::test_a_photo_that_is_judged_while_the_rename_happens_goes_to_a_person` — mvr 첫 실행
- `backend/tests/test_every_page_answers_as_the_doors_2026_12_26.py::test_a_running_live_inspection_follows_a_rename_to_the_name_of_a_defect_class` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_every_page_answers_as_the_doors_2026_12_26.py::test_the_preview_of_the_threshold_holds_what_the_doors_hold[record of now]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_every_page_answers_as_the_doors_2026_12_26.py::test_the_report_and_the_forecast_know_that_every_photo_is_asked[classifier]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_every_page_answers_as_the_doors_2026_12_26.py::test_the_report_and_the_forecast_know_that_every_photo_is_asked[patch]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_every_page_answers_as_the_doors_2026_12_26.py::test_the_report_and_the_forecast_of_a_project_without_a_good_label[classifier]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_every_page_answers_as_the_doors_2026_12_26.py::test_the_report_and_the_forecast_of_a_project_without_a_good_label[patch]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_good_label_change_waits_for_nobody_2026_12_24.py::test_a_result_stored_during_the_reading_is_read_in_the_commit` — mvr 첫 실행, mvr 복원과 동시 변경
- `backend/tests/test_good_label_change_waits_for_nobody_2026_12_24.py::test_one_person_makes_no_defect_good_while_the_good_label_changes` — mvr 첫 실행, mvr 복원과 동시 변경
- `backend/tests/test_good_label_change_waits_for_nobody_2026_12_24.py::test_the_reading_holds_neither_the_project_nor_the_catalogue[rename]` — mvr 복원과 동시 변경
- `backend/tests/test_good_label_readers_2026_12_24.py::test_a_former_defect_spelling_is_not_the_good_class_in_a_live_or_frozen_policy` — mvr 조건 제거 2
- `backend/tests/test_good_label_readers_2026_12_24.py::test_a_label_on_photos_alone_does_not_change_the_live_policy` — mvr 조건 제거
- `backend/tests/test_good_label_readers_2026_12_24.py::test_every_reader_of_the_good_label_has_an_answer_for_a_missed_defect` — mvr 첫 실행
- `backend/tests/test_good_label_readers_2026_12_24.py::test_the_log_is_read_once_per_question_and_again_after_a_change` — mvr 조건 제거
- `backend/tests/test_good_label_waiting_2026_12_24.py::test_the_number_of_misses_confirms_the_change_and_is_recorded` — mvr 첫 실행, mvr 복원과 동시 변경
- `backend/tests/test_good_label_waiting_2026_12_24.py::test_the_search_does_not_plan_with_the_miss_as_its_good_validation_photo` — mvr 첫 실행, mvr 복원과 동시 변경
- `backend/tests/test_hold_reasons_across_paths.py::test_a_model_pass_is_held_with_the_same_reason_on_every_path[True-True-\uc7ac\uac80-pass_candidate_held-watch]` — mvr 첫 실행
- `backend/tests/test_inspection_region.py::test_changed_rule_blocks_a_relaxation_until_the_new_area_is_assessed_and_a_missed_defect_blocks_it` — mvr 저장 결과·평가·도우미
- `backend/tests/test_inspection_region.py::test_region_zero_for_another_normal_label_cannot_clear_approval` — mvr 저장 결과·평가·도우미
- `backend/tests/test_inspection_region.py::test_run_holds_passes_when_the_model_was_not_evaluated_with_the_region` — mvr 저장 결과·평가·도우미
- `backend/tests/test_inspection_region.py::test_same_region_reevaluation_miss_keeps_approval_and_export_on_hold` — mvr 저장 결과·평가·도우미
- `backend/tests/test_join_labels_2026_12_26.py::test_a_board_undo_cannot_reinstate_the_old_good_role[FINE]` — mvr 첫 실행
- `backend/tests/test_join_labels_2026_12_26.py::test_a_board_undo_cannot_reinstate_the_old_good_role[Fine]` — mvr 첫 실행
- `backend/tests/test_join_labels_2026_12_26.py::test_a_cached_reevaluation_without_one_good_class_sends_a_recorded_miss_to_review[classes0]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_join_labels_2026_12_26.py::test_a_cached_reevaluation_without_one_good_class_sends_a_recorded_miss_to_review[classes1]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_join_labels_2026_12_26.py::test_a_deleted_good_label_is_not_an_undo_target` — mvr 첫 실행
- `backend/tests/test_join_labels_2026_12_26.py::test_a_request_can_only_use_a_label_in_the_catalogue_and_never_restores_an_alias[False]` — mvr 첫 실행
- `backend/tests/test_join_labels_2026_12_26.py::test_a_request_can_only_use_a_label_in_the_catalogue_and_never_restores_an_alias[True]` — mvr 첫 실행
- `backend/tests/test_join_labels_2026_12_26.py::test_exchange_expires_an_earlier_name_when_it_becomes_a_defect[attach-FINE]` — mvr 첫 실행
- `backend/tests/test_join_labels_2026_12_26.py::test_exchange_expires_an_earlier_name_when_it_becomes_a_defect[attach-Fine]` — mvr 첫 실행
- `backend/tests/test_join_labels_2026_12_26.py::test_exchange_expires_an_earlier_name_when_it_becomes_a_defect[new-FINE]` — mvr 첫 실행
- `backend/tests/test_join_labels_2026_12_26.py::test_exchange_expires_an_earlier_name_when_it_becomes_a_defect[new-Fine]` — mvr 첫 실행
- `backend/tests/test_join_labels_2026_12_26.py::test_exchange_expires_an_earlier_name_when_it_becomes_a_defect[pending-FINE]` — mvr 첫 실행
- `backend/tests/test_join_labels_2026_12_26.py::test_exchange_expires_an_earlier_name_when_it_becomes_a_defect[pending-Fine]` — mvr 첫 실행
- `backend/tests/test_join_labels_2026_12_26.py::test_exchange_refuses_an_earlier_name_before_it_becomes_a_defect[attach-FINE]` — mvg 51929579304, mvr 조건 제거
- `backend/tests/test_join_labels_2026_12_26.py::test_exchange_refuses_an_earlier_name_before_it_becomes_a_defect[attach-Fine]` — mvg 51929579304, mvr 조건 제거
- `backend/tests/test_join_labels_2026_12_26.py::test_exchange_refuses_an_earlier_name_before_it_becomes_a_defect[new-FINE]` — mvr 조건 제거
- `backend/tests/test_join_labels_2026_12_26.py::test_exchange_refuses_an_earlier_name_before_it_becomes_a_defect[new-Fine]` — mvr 조건 제거
- `backend/tests/test_join_labels_2026_12_26.py::test_exchange_refuses_an_earlier_name_before_it_becomes_a_defect[pending-FINE]` — mvg 51929579304, mvr 조건 제거
- `backend/tests/test_join_labels_2026_12_26.py::test_exchange_refuses_an_earlier_name_before_it_becomes_a_defect[pending-Fine]` — mvg 51929579304, mvr 조건 제거
- `backend/tests/test_join_labels_2026_12_26.py::test_new_copy_cannot_restore_a_recorded_defect_under_a_good_alias[FINE]` — mvr 조건 제거
- `backend/tests/test_join_labels_2026_12_26.py::test_new_copy_cannot_restore_a_recorded_defect_under_a_good_alias[Fine]` — mvr 조건 제거
- `backend/tests/test_join_secondlabel_2026_12_26.py::test_2_two_model_classes_have_good_names` — mvr 조건 제거
- `backend/tests/test_join_secondlabel_2026_12_26.py::test_3_a_single_class_but_no_pass_line` — mvr 조건 제거
- `backend/tests/test_join_secondlabel_2026_12_26.py::test_4_the_role_is_gone_before_a_new_label_takes_the_name` — mvg 51929579304, mvg 51931987341, mvr 조건 제거
- `backend/tests/test_join_secondlabel_2026_12_26.py::test_a_defect_keeps_its_old_name_out_of_the_good_class[1a]` — mvg 51929579304, mvg 51931987341
- `backend/tests/test_join_secondlabel_2026_12_26.py::test_a_defect_keeps_its_old_name_out_of_the_good_class[1b]` — mvg 51929579304, mvg 51931987341
- `backend/tests/test_join_secondlabel_2026_12_26.py::test_excluded_photos_cannot_restore_a_defect_under_a_good_alias` — mvr 조건 제거
- `backend/tests/test_label_names_2026_12_25.py::test_a_renamed_good_label_of_then_is_no_defect_of_the_record` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_label_twins_2026_12_25.py::test_an_excluded_photo_of_a_deleted_twin_does_not_return_as_a_good_one` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_missed_evidence.py::test_a_lower_cut_off_adds_misses_and_a_higher_one_keeps_them` — mvg 51929579304
- `backend/tests/test_missed_evidence.py::test_a_missed_defect_keeps_its_meaning_when_it_takes_the_earlier_good_name` — mvr 첫 실행
- `backend/tests/test_missed_evidence.py::test_a_new_copy_does_not_follow_a_rename_older_than_the_miss[False]` — mvr 첫 실행
- `backend/tests/test_missed_evidence.py::test_a_new_copy_does_not_follow_a_rename_older_than_the_miss[True]` — mvr 첫 실행
- `backend/tests/test_missed_evidence.py::test_a_removed_miss_keeps_the_new_defect_name_when_good_takes_its_old_name` — mvr 첫 실행
- `backend/tests/test_missed_evidence.py::test_refresh_copies_before_writing_and_can_resume` — mvr 다시 실행
- `backend/tests/test_missed_evidence.py::test_reusing_a_class_name_leaves_the_miss_request_and_agreed_marks_with_the_renamed_class[detection]` — mvr 첫 실행
- `backend/tests/test_missed_evidence.py::test_reusing_a_class_name_leaves_the_miss_request_and_agreed_marks_with_the_renamed_class[segmentation]` — mvr 첫 실행
- `backend/tests/test_missed_evidence.py::test_reusing_the_old_defect_name_does_not_take_the_record` — mvr 첫 실행
- `backend/tests/test_model_without_the_good_class_2026_12_26.py::test_a_model_that_knows_a_standing_earlier_name_passes` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_model_without_the_good_class_2026_12_26.py::test_a_model_with_two_good_classes_passes_nothing[before the repair-no pass line]` — mvr 첫 실행
- `backend/tests/test_model_without_the_good_class_2026_12_26.py::test_a_model_with_two_good_classes_passes_nothing[before the repair-pass line]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_model_without_the_good_class_2026_12_26.py::test_a_model_with_two_good_classes_passes_nothing[deleted before the update-no pass line]` — mvr 첫 실행
- `backend/tests/test_model_without_the_good_class_2026_12_26.py::test_a_model_with_two_good_classes_passes_nothing[deleted before the update-pass line]` — mvr 첫 실행
- `backend/tests/test_model_without_the_good_class_2026_12_26.py::test_a_model_with_two_good_classes_passes_nothing[name of a defect-no pass line]` — mvr 첫 실행
- `backend/tests/test_model_without_the_good_class_2026_12_26.py::test_a_model_with_two_good_classes_passes_nothing[name of a defect-pass line]` — mvr 첫 실행
- `backend/tests/test_model_without_the_good_class_2026_12_26.py::test_a_model_with_two_good_classes_passes_nothing[renamed before the update-no pass line]` — mvr 첫 실행
- `backend/tests/test_model_without_the_good_class_2026_12_26.py::test_a_model_with_two_good_classes_passes_nothing[renamed before the update-pass line]` — mvr 첫 실행
- `backend/tests/test_model_without_the_good_class_2026_12_26.py::test_a_project_without_a_good_label_counts_its_good_classes_as_before` — mvr 첫 실행, mvg 51929579304, mvg 51931987341
- `backend/tests/test_model_without_the_good_class_2026_12_26.py::test_a_project_without_a_role_policy_keeps_its_fallback[good]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_model_without_the_good_class_2026_12_26.py::test_an_open_policy_cannot_override_the_wrong_recorded_class[0.99]` — mvr 조건 제거
- `backend/tests/test_model_without_the_good_class_2026_12_26.py::test_an_open_policy_cannot_override_the_wrong_recorded_class[1.0]` — mvr 조건 제거
- `backend/tests/test_model_without_the_good_class_2026_12_26.py::test_every_photo_goes_to_a_person_at_every_door[label never learned]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_model_without_the_good_class_2026_12_26.py::test_every_photo_goes_to_a_person_at_every_door[name taken in capitals]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_model_without_the_good_class_2026_12_26.py::test_every_photo_goes_to_a_person_at_every_door[name taken]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_model_without_the_good_class_2026_12_26.py::test_every_photo_goes_to_a_person_at_every_door[start in capitals]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_model_without_the_good_class_2026_12_26.py::test_every_photo_goes_to_a_person_at_every_door[start]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_model_without_the_good_class_2026_12_26.py::test_the_line_refuses_such_a_model[two good classes]` — mvr 첫 실행
- `backend/tests/test_model_without_the_good_class_2026_12_26.py::test_what_a_person_finds_on_such_a_photo_is_no_evidence_for_the_model` — mvr 첫 실행
- `backend/tests/test_names_of_deleted_labels_2026_12_25.py::test_the_last_name_of_a_deleted_twin_is_its_own_where_an_evaluation_knows_it[approved composed]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_names_of_deleted_labels_2026_12_25.py::test_the_last_name_of_a_deleted_twin_is_its_own_where_an_evaluation_knows_it[approved decomposed]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_names_of_deleted_labels_2026_12_25.py::test_the_name_of_a_deleted_twin_is_not_free_by_way_of_its_last_one[approved composed-by one name]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_names_of_deleted_labels_2026_12_25.py::test_the_name_of_a_deleted_twin_is_not_free_by_way_of_its_last_one[approved composed-by two names]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_names_of_deleted_labels_2026_12_25.py::test_the_name_of_a_deleted_twin_is_not_free_by_way_of_its_last_one[approved decomposed-by one name]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_names_of_deleted_labels_2026_12_25.py::test_the_name_of_a_deleted_twin_is_not_free_by_way_of_its_last_one[approved decomposed-by two names]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_names_of_deleted_labels_2026_12_25.py::test_the_same_model_without_a_miss_passes_at_every_door` — mvr 첫 실행, mvg 51929579304, mvg 51931987341
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_a_changed_file_holds_the_pass_at_the_single_photo` — mvr 저장 결과·평가·도우미, mvr 36건
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_a_line_request_asks_once_and_the_next_one_does_not_ask[classification]` — mvr 저장 결과·평가·도우미, mvr 36건, mvr 라인 추적
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_a_result_file_that_is_a_link[anomaly]` — mvr 저장 결과·평가·도우미
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_a_result_file_that_is_a_link[classification]` — mvr 저장 결과·평가·도우미
- `backend/tests/test_one_checked_reading_2026_12_25.py::test_a_result_file_that_is_a_link[segmentation]` — mvr 저장 결과·평가·도우미
- `backend/tests/test_only_the_learned_good_class_passes_2026_12_26.py::test_a_model_with_a_pass_line_for_the_good_class_of_today_passes` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_region_hidden.py::test_the_report_says_recheck_for_an_outlived_pass_and_what_was_said` — mvr 저장 결과·평가·도우미
- `backend/tests/test_region_hidden.py::test_unreadable_settings_give_an_answer_and_no_pass` — mvr 저장 결과·평가·도우미
- `backend/tests/test_same_name_2026_12_25.py::test_a_detector_gets_no_twin_of_a_class` — mvr 첫 실행
- `backend/tests/test_single_photo_door_2026_12_25.py::test_a_miss_in_the_stored_evaluation_holds_at_six_doors` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_single_photo_door_2026_12_25.py::test_a_single_answer_does_not_outlive_the_files_or_region_it_read[during]` — mvg 51929579304
- `backend/tests/test_single_photo_door_2026_12_25.py::test_a_single_answer_does_not_outlive_the_files_or_region_it_read[region]` — mvg 51929579304
- `backend/tests/test_single_photo_door_2026_12_25.py::test_a_single_answer_does_not_outlive_the_files_or_region_it_read[same bytes]` — mvg 51929579304
- `backend/tests/test_single_photo_door_2026_12_25.py::test_a_single_answer_does_not_outlive_the_files_or_region_it_read[stop]` — mvg 51929579304
- `backend/tests/test_single_photo_door_2026_12_25.py::test_evidence_that_is_not_confirmed_holds_at_six_doors` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_single_photo_door_2026_12_25.py::test_six_doors_hold_a_photo_for_one_reason[a change seen]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_single_photo_door_2026_12_25.py::test_six_doors_hold_a_photo_for_one_reason[another region]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_single_photo_door_2026_12_25.py::test_six_doors_hold_a_photo_for_one_reason[back in operation]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_single_photo_door_2026_12_25.py::test_six_doors_hold_a_photo_for_one_reason[changed region and drift]` — mvg 51929579304
- `backend/tests/test_single_photo_door_2026_12_25.py::test_six_doors_hold_a_photo_for_one_reason[masked region and drift]` — mvg 51929579304, mvg 51931987341
- `backend/tests/test_single_photo_door_2026_12_25.py::test_six_doors_hold_a_photo_for_one_reason[masked region]` — mvg 51929579304
- `backend/tests/test_single_photo_door_2026_12_25.py::test_six_doors_hold_a_photo_for_one_reason[too few defects and a change seen]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_single_photo_door_2026_12_25.py::test_six_doors_hold_a_photo_for_one_reason[too few defects and another region]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_single_photo_door_2026_12_25.py::test_six_doors_hold_a_photo_for_one_reason[too few defects]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_single_photo_door_2026_12_25.py::test_the_other_kinds_hold_a_photo_for_one_reason[anomaly-a change seen]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_single_photo_door_2026_12_25.py::test_the_other_kinds_hold_a_photo_for_one_reason[anomaly-another region]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_single_photo_door_2026_12_25.py::test_the_other_kinds_hold_a_photo_for_one_reason[anomaly-back in operation]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_single_photo_door_2026_12_25.py::test_the_other_kinds_hold_a_photo_for_one_reason[anomaly-changed region and drift]` — mvg 51929579304
- `backend/tests/test_single_photo_door_2026_12_25.py::test_the_other_kinds_hold_a_photo_for_one_reason[anomaly-masked region and drift]` — mvg 51929579304, mvg 51931987341
- `backend/tests/test_single_photo_door_2026_12_25.py::test_the_other_kinds_hold_a_photo_for_one_reason[anomaly-masked region]` — mvg 51929579304
- `backend/tests/test_single_photo_door_2026_12_25.py::test_the_other_kinds_hold_a_photo_for_one_reason[anomaly-too few defects and a change seen]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_single_photo_door_2026_12_25.py::test_the_other_kinds_hold_a_photo_for_one_reason[anomaly-too few defects and another region]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_single_photo_door_2026_12_25.py::test_the_other_kinds_hold_a_photo_for_one_reason[anomaly-too few defects]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_single_photo_door_2026_12_25.py::test_the_other_kinds_hold_a_photo_for_one_reason[detection-a change seen]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_single_photo_door_2026_12_25.py::test_the_other_kinds_hold_a_photo_for_one_reason[detection-another region]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_single_photo_door_2026_12_25.py::test_the_other_kinds_hold_a_photo_for_one_reason[detection-back in operation]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_single_photo_door_2026_12_25.py::test_the_other_kinds_hold_a_photo_for_one_reason[detection-changed region and drift]` — mvg 51929579304
- `backend/tests/test_single_photo_door_2026_12_25.py::test_the_other_kinds_hold_a_photo_for_one_reason[detection-masked region and drift]` — mvg 51929579304, mvg 51931987341
- `backend/tests/test_single_photo_door_2026_12_25.py::test_the_other_kinds_hold_a_photo_for_one_reason[detection-masked region]` — mvg 51929579304
- `backend/tests/test_single_photo_door_2026_12_25.py::test_the_other_kinds_hold_a_photo_for_one_reason[detection-too few defects and a change seen]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_single_photo_door_2026_12_25.py::test_the_other_kinds_hold_a_photo_for_one_reason[detection-too few defects and another region]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_single_photo_door_2026_12_25.py::test_the_other_kinds_hold_a_photo_for_one_reason[detection-too few defects]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_single_photo_door_2026_12_25.py::test_the_other_kinds_hold_a_photo_for_one_reason[segmentation-a change seen]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_single_photo_door_2026_12_25.py::test_the_other_kinds_hold_a_photo_for_one_reason[segmentation-another region]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_single_photo_door_2026_12_25.py::test_the_other_kinds_hold_a_photo_for_one_reason[segmentation-back in operation]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_single_photo_door_2026_12_25.py::test_the_other_kinds_hold_a_photo_for_one_reason[segmentation-changed region and drift]` — mvg 51929579304
- `backend/tests/test_single_photo_door_2026_12_25.py::test_the_other_kinds_hold_a_photo_for_one_reason[segmentation-masked region and drift]` — mvg 51929579304, mvg 51931987341
- `backend/tests/test_single_photo_door_2026_12_25.py::test_the_other_kinds_hold_a_photo_for_one_reason[segmentation-masked region]` — mvg 51929579304
- `backend/tests/test_single_photo_door_2026_12_25.py::test_the_other_kinds_hold_a_photo_for_one_reason[segmentation-too few defects and a change seen]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_single_photo_door_2026_12_25.py::test_the_other_kinds_hold_a_photo_for_one_reason[segmentation-too few defects and another region]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_single_photo_door_2026_12_25.py::test_the_other_kinds_hold_a_photo_for_one_reason[segmentation-too few defects]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_single_photo_door_2026_12_25.py::test_the_other_kinds_out_of_operation[anomaly]` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_single_photo_door_2026_12_25.py::test_the_other_kinds_pass_without_a_hold[anomaly]` — mvr 첫 실행, mvg 51929579304, mvg 51931987341, mvg 51934404558
- `backend/tests/test_single_photo_door_2026_12_25.py::test_the_other_kinds_pass_without_a_hold[detection]` — mvr 첫 실행, mvg 51929579304, mvg 51931987341
- `backend/tests/test_single_photo_door_2026_12_25.py::test_the_other_kinds_pass_without_a_hold[segmentation]` — mvr 첫 실행, mvg 51929579304, mvg 51931987341, mvg 51934404558
- `backend/tests/test_single_photo_door_2026_12_25.py::test_the_single_photo_leaves_nothing_behind` — mvr 첫 실행, mvg 51929579304
- `backend/tests/test_single_photo_door_2026_12_25.py::test_without_a_hold_a_photo_passes_at_every_door` — mvr 첫 실행, mvg 51929579304, mvg 51931987341
- `backend/tests/test_stored_misses_2026_12_24.py::test_every_view_of_a_replayed_evaluation_keeps_the_misses` — mvg 51929579304
- `backend/tests/test_unreadable_results_2026_12_25.py::test_the_choice_of_the_operating_model_asks_why[a later evaluation]` — mvr 저장 결과·평가·도우미
- `backend/tests/test_unreadable_results_2026_12_25.py::test_the_choice_of_the_operating_model_asks_why[a row without its answer]` — mvr 저장 결과·평가·도우미
- `backend/tests/test_unreadable_results_2026_12_25.py::test_the_choice_of_the_operating_model_asks_why[a row without the answer of the model]` — mvr 저장 결과·평가·도우미
- `backend/tests/test_unreadable_results_2026_12_25.py::test_the_choice_of_the_operating_model_asks_why[a row]` — mvr 저장 결과·평가·도우미
- `backend/tests/test_unreadable_results_2026_12_25.py::test_the_choice_of_the_operating_model_asks_why[a stored comparison]` — mvr 저장 결과·평가·도우미
- `backend/tests/test_unreadable_results_2026_12_25.py::test_the_choice_of_the_operating_model_asks_why[the list of rows]` — mvr 저장 결과·평가·도우미
- `backend/tests/test_v2_training_options.py::test_an_all_good_candidate_misses_the_recorded_defect[classification_rows]` — mvr 저장 결과·평가·도우미
