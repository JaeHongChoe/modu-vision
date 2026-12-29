# 오늘의 집계, 서명 보고서 첫 장, 한 장씩 확인 통합 기록

2026-12-26 · 기준 `d2aca5db1` · 마지막 코드와 시험 `53c2208c6`

같은 날 같은 검사에서 처리한 6장은 합격 3장, 불합격 1장, 확인 대기 2장으로 일치했다. 처음에 여섯 장 모두 재검으로 보냈고 그중 네 장을 확정했다. 오늘에는 지금 확인할 두 장이 남았다. 확정한 사진 네 장의 수율은 75.0%이고, 처음 재검률은 100.0%다.

마지막 재검 한 장의 이견을 정리한 뒤에도 Z로 되돌릴 수 있었다. 서명 보고서는 현재 검사 영역과 두 사람 확인 이력을 모두 넣었을 때도 서명란까지 A4 첫 장에 들어갔다. 과거 동의를 철회한 경우의 계산 M1은 통합 담당자가 이어서 처리한다.

mvr에서 마지막으로 확인한 집계·평가표·보고서 시험 9개 파일은 480건 통과, 예상 실패 1건이었다. mvg web 51944478902의 단위 시험은 2,800건이 통과했다. mvr에서 실제 백엔드로 앞서 실패한 사례를 포함해 다시 고른 13건도 모두 통과했다. 개발 서버에서만 실행하는 별도 10개 파일 중 예상 실패 한 건은 실행에 따라 결과가 달라 두 실행을 함께 기록했다.

| 순서 | 검토가 끝난 변경 | 병합 커밋 | 충돌 파일 |
| --- | --- | --- | ---: |
| 1 | ft-resultcounts-1 `d1a1766a1` | `b5fbd3a90` | 44 |
| 2 | fx-papers-1 `4003b71f5` | `bf51d60b4` | 5 |
| 3 | fx-undokeys-1 `0cd99977f` | `673b48295` | 1 |

첫 병합에서는 44개 파일의 91곳이 충돌했다. 두 번째는 5개 파일, 세 번째는 한 파일의 3곳이다. 기존 판정 권한과 이력을 읽는 다섯 파일은 기준 커밋과 같다. `review_claims.py`, `photo_history.py`, `record_recovery.py`, `opinions.py`, `history_entries.py`다.

## 판정과 장수

처음 재검은 검사 당시 사람에게 보낸 사진이다. 이후 확정하거나 되돌려도 바뀌지 않는다. 확인 대기는 지금 판정이 재검인 사진이다. 사람이 합격으로 확정했어도 합격이 보류된 사진은 여기에 남는다. 불합격은 바로 효력이 있다. 미처리는 두 집계에서 빼며, 사진 없이 처리 완료한 기록에도 확인 대기와 되돌리기가 없다.

| 충돌한 파일 | 합친 기준과 확인 사례 |
| --- | --- |
| `field_evidence.py`, `pass_progress.py`, `test_field_evidence.py` | `field_evidence.word`로 한 기록을 읽고 `summarize`로 부품을 센다. `field_tally.py`는 같은 판정을 부품별로 저장한다. 저장한 집계의 같은 부품만 예상 속도에 넣는다. 미확인 부품 뒤의 유리한 값, 표본 밖 사진, 학습에 쓴 사진, 재지정 전 접수와 이어진 부품을 뺀다. 기록을 다시 읽을 때도 손상된 배정의 연결을 보존한다. |
| `evaluation_records.py`, `evaluation_sheets.py`, `test_evaluation_sheets.py`, `test_evaluation_sheet_basis.py`, `test_crosscheck_evalsheet_2026_12_22.py` | 앞선 평가표가 읽는 현재 판정과 사진 묶음을 유지했다. `supports_good`으로 이력이 뒷받침하지 않는 양품을 거른다. 두 사람 확인을 켠 뒤 합격과 불합격을 각각 평가표, 전체 추이, 삭제한 검사 집계에서 대조한다(S335). |
| `home_summary.py`, `inspection.py`, `test_crosscheck_resultcounts_2026_12_22.py` | 같은 설정으로 센 응답만 준다. `review_counts.at_one_moment` 안에서 집계하며 설정이 계속 바뀐 프로젝트는 이름을 알리고 세지 않는다. 한 번에 하나만 읽을 때 첫 쪽이 집계 불가여도 다음 쪽에서 두 번째 프로젝트를 받는다. 손상된 파일은 기존 안내로 넘기고 비교 진행 중 오류는 다시 올린다. 목록과 검사 요약은 읽는 역할에 따라 기존에 허용한 내용만 보인다. |
| `operation_trends.py`, `line_inference.py`, `routing_forecast.py`, `response_models.py` | 최초 재검과 현재 대기를 분리했다. 라인 응답과 운영 추이에서 기존 판정 규칙을 유지하고 삭제된 검사 중 대기한 수를 별도로 표시한다. 예측과 자동 합격 진행은 저장 평가를 한 번 읽어 함께 쓴다. 정답 미확인은 양품에서 뺀다. |
| `report_cover.py`, `report_tables.py`, `reports.py` | 한 시점에 읽은 보고서를 검증하는 기존 절차와 현재 검사 영역을 유지했다. 최초 재검은 접수 당시 보류를 반영하고 재검이 된 합격은 현재 판정에서 뺀다. |
| `homeHooks.ts`, `StartScreen.tsx`, `TodayQueue.tsx`, `OperationOverview.tsx` | 중지와 집계하지 못한 프로젝트를 구분한다. 판정별 복사와 자동 합격 보류 안내도 남겼다. 다른 쪽에서 집계한 프로젝트는 한 번만 표시한다. |
| `api/http/index.ts`, `api/http/mapping.ts`, `api/inspection.ts`, `domain/reviewOpinion.ts` | 처리 완료와 판정 근거를 보존했다. 정답 199/200은 ‘99% 초과’다. 찾은 불량의 비율은 `foundText`로 내린다. 자동 합격 카드에서 예상 범위는 한 번만 쓴다(S28). |
| `ReviewMode.tsx`, `SecondCheckNotice.tsx`, `useDecisions.ts`, `useDecisions.test.ts` | 요청 중인 사진과 이 창에서 답한 사진을 구분했다. 사진 없는 기록도 전송·저장·실패를 동일하게 기록하고 성공과 실패 양쪽에서 전송 표시를 지운다. 처리 완료한 기록은 확인 대기에서 제외하고 Z로 되돌릴 수 없게 했다. 자신의 합격을 다시 확인할 수 없는 이유도 남겼다. |
| `messages.ts`, `messages.review.ts`, `manualPhrases.test.ts`, `evaluation_sheet_fixture.py`, `trends.spec.ts`, `help-report.spec.ts` | 안내, 시험 자료, 브라우저의 기대값을 각 화면의 실제 집계 단위와 맞췄다. |
| 설명서 `administrator.md`, `glossary.md`, `inspector.md`, `quality.md`, `reports.md` | 확인 대기와 처리 완료, 읽기 전용으로 연 사진, 다시 확정하는 방법과 기록 단위를 함께 설명한다. |
| `apiTypes.ts`, `generated.ts`, `assistant-coverage.md` | 세 생성기로 만들었다. |

## 서명 보고서 첫 장

- `report_tables.py`는 모델 보고서의 학습 후 변경을 먼저 읽는다. 검사 보고서는 `report_cover.py`에 `returned`로 재검이 된 사진과 그 이유를 전한다. 이전 인자와 `data_change` 호출은 남기지 않았다. ‘두 사람 확인 목록의 답’과 ‘현재 검사 영역’을 함께 쓴다. 시험 검사의 동의는 시험 여부를 함께 넘긴다.
- `evaluation_sheets.py`의 사진 분류는 그대로 두었다. 양품 중 삭제한 검사에만 남은 사진 수를 따로 센다. 예전 평가표에 이 값이 없으면 0으로 바꾸지 않는다. `evaluation-sheet.md`는 검사 기록을 건으로, 사진을 장으로 쓰고 지금 합격을 보류한 사진을 확인 대기에 넣는다고 적었다.
- `lineHooks.ts`는 기존 내려받기 경로를 유지하고 프로젝트와 날짜, 저장 시각을 담는다. 유효한 평가 수치가 없는 표지는 사진이 바뀐 사실만 말한다.

## 병합 뒤 따로 맞춘 곳

| 커밋 | 조건과 재현 |
| --- | --- |
| `64637aa3d`, `bfadd82e6` | R94. 시작하지 못한 프로젝트는 쪽을 나누기 전에 거른다. 나머지는 요약을 못 줘도 한 자리를 쓰고, 집계 중인 프로젝트도 읽은 목록에 남긴다. 누락된 요약이 있는 103개를 100개와 3개로 나눠 웹과 도우미의 다음 시작 위치를 확인한다. 설정 비교는 `review_counts`에 두었다. |
| `8351f1a8c`, `1873d0f50` | C5. 저장 집계와 원기록 계산에서 부품을 같은 시점까지 센다. 접수 시각은 저장 전에 정하고 손상된 연결을 고친 전후에도 두 결과를 대조한다. |
| `41e3d7427` | 평가 수치가 없고 사진 변경이 있는 표지에서 평가 수치에 관한 문장이 나오지 않는지 검사한다. |
| `673b48295`, `de7b2f441` | 세 번째 병합에서 같은 파일의 충돌 세 곳은 되돌리기 대상 검사, 읽기 전용 안내, 마지막 판정 단추다. ‘이전’으로 연 재검은 P와 F를 막고 목록에서 열면 다시 판정할 수 있다(S162). 이 창에서 확인한 사진은 방문한 목록에 남기고 전송 중인 사진만 저장 중으로 표시한다. 같은 사진을 다시 저장할 때 Z는 저장 중이라고 알린다. 되돌릴 기록의 종류를 보낸다. 마침 안내와 검사 제목, 목록 표시가 함께 두 번째 확인을 기다리는지 검사한다. |
| `2ea6db359` | S470. 마지막 한 장의 이견 정리 직후 재검 목록이 먼저 비고 불합격 목록이 늦게 도착하는 동안, 같은 프로젝트와 검사에서만 방금 정리한 행을 유지한다. 두 응답 뒤 Z로 실제 정리를 되돌린다. |
| `9f61b7dff`, `4813239b4` | 두 사람 확인을 꺼도 연결할 수 없는 답이 남은 경우 기존 `ANSWERED` 조건을 일반·삭제 집계에 함께 적용한다. 평가표와 운영 추이의 대기 수를 대조한다. |

추가로 `d18ae568d`에서 두 화면 크기에서 각각 P와 F로 목록에서 다시 판정했다. 두 크기 모두 ‘이전’에서는 두 키를 다 막는다. `94e118c51`에서 역할별 마침과 대기 안내를, `5b76491cc`에서 이견 정리 후 실제 불합격을 대조했다. `99dead46b`에서 모든 이력이 있는 긴 표지의 A4 인쇄를 맞췄다. 개별 실패와 수정은 실행 결과에 적었다.

엄격한 예상 실패 표시는 승인된 집계 변경에서 고친 C3·C4·C5·C6·C7·C9·C11·C14만 해제했다. C3은 되돌리기 전의 최초 재검, C4는 미처리 제외, C5는 부품 자격과 접수 시점, C6은 한 번 읽은 저장 평가, C7은 첫날 기록, C9는 요청과 응답의 시점, C11은 관측이 없는 놓침, C14는 정답 미확인의 양품 제외를 검증한다. C12는 판정 기준을 되돌렸을 때의 문제로, 엄격한 예상 실패를 유지했다. 통합 과정에서 새로 예상 실패로 돌린 검사는 없다.

## 읽은 범위

자동으로 합쳐진 파일 중 양쪽이 모두 바꾼 것은 순서대로 62개, 12개, 3개다. 첫 병합은 공통 조상이 두 개였다. 하나만 기준으로 삼아 우선 157개를 대조하고, 두 조상을 합친 기준에서 다시 골라 62개가 모두 들어 있음을 확인했다. 같은 파일이 다음 병합에도 나올 수 있다. 아래 파일들은 코드로 공통 조상·양쪽 부모·병합본의 전문을 읽어 줄별로 비교했다. 부모별 줄의 증감을 대조할 때 따로 옮긴 설정 비교 함수와 그 시험 외에 설명되지 않는 차이는 없었다. 문맥은 바뀐 부분과 호출부를 중심으로 검토했다. 별도로 전문을 읽은 파일은 `home_summary.py`, `review_counts.py`, `collection_pages.py`, `resultOutcome.ts`, `SecondCheckNotice.tsx`, `useReviewSteps.ts`, `RunStatus.tsx` 등이다. 생성물은 생성기 결과로 확인했다.

### 집계 병합에서 양쪽 부모의 내용이 함께 남음 (55개)

- 최상위 `README.md`
- `backend/api/v2/` `review_claims.py`, `review_queue.py`, `second_check_raise.py`
- `backend/tests/` `test_api_v2_report_cover.py`, `test_api_v2_reports.py`, `test_pass_progress.py`, `test_v2_operation_trends.py`
- `docs/manual/` `auto-pass.md`, `pilot.md`, `quick-start.md`
- `docs/rebuild/` `api-v2.md`
- `web/e2e-http/` `apply.spec.ts`, `journey.spec.ts`, `lifecycle.spec.ts`, `line.spec.ts`, `operation-review-order.spec.ts`, `operation-samples.spec.ts`, `operation.spec.ts`, `today-single.spec.ts`
- `web/e2e-team/` `line-review.spec.ts`, `second-check.spec.ts`, `team.spec.ts`
- `web/e2e/` `adopt.spec.ts`, `apply.spec.ts`, `evidence.spec.ts`, `explanation.spec.ts`, `project-access.spec.ts`, `review-state.spec.ts`, `review-steady.spec.ts`, `smoke.spec.ts`
- `web/src/api/fake/` `access.ts`
- `web/src/api/` `gpu.ts`, `hooks.ts`, `passEvidence.ts`, `projectAccess.ts`, `types.ts`
- `web/src/api/http/` `mapping.test.ts`, `siteFolders.test.ts`, `siteHttp.ts`
- `web/src/assistant/` `RunTimeline.test.ts`
- `web/src/domain/` `inspection.test.ts`, `inspection.ts`, `resumeStep.test.ts`
- `web/src/` `messages.access.ts`, `messages.assistantLocal.ts`, `messages.evidence.ts`, `messages.field.ts`, `messages.home.ts`, `messages.operation.ts`
- `web/src/screens/help/` `manual.test.ts`
- `web/src/screens/operation/` `PassCriterionCard.tsx`
- `web/src/screens/result/` `RoutingForecast.tsx`
- `web/src/screens/train/` `TrainingCurves.test.tsx`
- `web/src/styles/` `apply.css`

### 집계 병합에서 통합본과 같음 (2개)

- `backend/tests/` `test_crosscheck_join_2026_12_23.py`, `test_one_verdict_at_every_exit.py`

### 집계 병합에서 승인본과 같음 (1개)

- `backend/api/v2/` `report_sorting.py`

### 집계 병합에서 양쪽이 같음 (4개)

- `backend/api/v2/` `report_sample.py`
- `web/src/api/fake/` `sampleReport.ts`
- `web/src/` `messages.report.ts`
- `web/src/screens/help/` `FirstGuide.tsx`

### 보고서 병합에서 양쪽 부모의 내용이 함께 남음 (12개)

- `backend/api/v2/` `report_evaluation.py`
- `backend/tests/` `test_api_v2.py`, `test_api_v2_reports.py`
- `src/renderer/services/generated/` `apiTypes.ts`
- `web/e2e-http/` `evaluation-sheet.spec.ts`
- `web/e2e/` `line.spec.ts`, `trends.spec.ts`
- `web/src/api/` `generated.ts`
- `web/src/` `messages.evaluation.ts`
- `web/src/screens/access/` `ProjectRoute.tsx`
- `web/src/screens/operation/` `SheetFigures.test.tsx`, `SheetFigures.tsx`

### 되돌리기 병합에서 양쪽 부모의 내용이 함께 남음 (2개)

- `web/e2e/` `apply.spec.ts`
- `web/src/screens/access/` `SecondInspectionCheck.tsx`

### 되돌리기 병합에서 통합본과 같음 (1개)

- `web/src/screens/inspection/` `useDecisions.ts`

### 첫 병합에서 추가로 대조한 파일 (95개)

- `backend/api/v2/` `__init__.py`, `enhancement.py`, `evaluation_newness.py`, `photo_identity.py`, `report_evaluation.py`, `restored_state.py`, `review_counts.py`, `routes.py`, `sample_project.py`, `store.py`, `task_availability.py`, `unnumbered_parts.py`
- `backend/tests/` `test_acceptance_object_ids.py`, `test_api_v2.py`, `test_automatic_training.py`, `test_crosscheck_existing_evalsheet_2026_12_22.py`, `test_crosscheck_paths.py`, `test_drift_watch.py`, `test_label_quality.py`, `test_review_counts.py`, `test_v2_data_readiness.py`
- `docs/` `deploy.md`
- `docs/manual/` `README.md`, `evaluation-sheet.md`
- `docs/rebuild/` `crosscheck-evalsheet-2026-12-22.md`, `first-day-simplicity-2026-12-22.md`, `ft-evalsheet-1-2026-12-22.md`, `ft-resultcounts-1-2026-12-22.md`
- `web/e2e-http/` `automatic_training_fixture.py`, `calibration.spec.ts`, `evaluation-sheet.spec.ts`, `evaluation_charts_fixture.py`, `evaluation_fixture.py`, `first-day.spec.ts`, `open_gate_fixture.py`, `oriented.spec.ts`, `pass-progress.spec.ts`, `region.spec.ts`, `routing.spec.ts`
- `web/e2e-team/` `first-guide.spec.ts`, `help.spec.ts`
- `web/src/api/` `evaluationSheets.ts`, `lifecycle.ts`, `lifecycleHooks.ts`, `training.ts`
- `web/src/api/fake/` `index.ts`, `lifecycle.ts`
- `web/src/api/http/` `adopt.test.ts`, `evaluationHttp.test.ts`, `lifecycleHttp.ts`
- `web/src/components/` `NextTrainingButton.tsx`
- `web/src/domain/` `checks.test.ts`, `checks.ts`, `nextStep.test.ts`, `nextStep.ts`, `passProgress.test.ts`, `passProgress.ts`, `reviewCapacity.test.ts`, `reviewCapacity.ts`, `tasks.ts`, `thresholdPreview.test.ts`, `thresholdPreview.ts`, `training.test.ts`, `training.ts`
- `web/src/` `messages.counts.ts`, `messages.evalcharts.ts`, `messages.evaluation.ts`, `messages.help.ts`, `messages.lifecycle.ts`, `messages.synthetic.ts`
- `web/src/screens/` `TrainScreen.tsx`
- `web/src/screens/data/` `ClassificationBoard.tsx`, `DataScreen.tsx`, `GoodOnlyLead.tsx`, `NormalQuestion.tsx`, `SegmentationEditor.tsx`, `useNormalLabel.ts`
- `web/src/screens/help/` `guideState.test.ts`, `guideState.ts`, `manual.ts`
- `web/src/screens/operation/` `EvaluationSheets.tsx`, `OperationScreen.tsx`, `SheetFigures.test.tsx`, `SheetFigures.tsx`, `TrendsScreen.tsx`, `evaluation.css`
- `web/src/screens/result/` `ApplyBar.tsx`, `ModelNote.test.tsx`, `ModelNote.tsx`, `PassEvidence.tsx`, `PassProgress.tsx`, `ReportButton.tsx`, `ReviewView.tsx`, `ThresholdPreview.tsx`
- `web/src/styles/` `pass-progress.css`

### 추가 파일과 저장 항목

세 승인본에서 들어온 파일은 36개다. 통합 중에는 이 기록만 새로 만들었다. 새 데이터베이스 표는 없다. 오늘 응답의 `places`는 다음 쪽으로 넘어가는 자리 수이고, 평가표의 `goodInDeletedRuns`는 기존 기록에서 알 수 없으면 비워 둔다.

- `backend/api/v2/` `report_first_page.py`
- `backend/tests/` `test_papers_first_page_2026_12_24.py`
- `docs/rebuild/` `crosscheck-resultcounts-2026-12-22.md`, `ft-resultcounts-1-fixes-2026-12-22.md`, `papers-first-page-report-2026-12-24.md`, `undo-keys-report-2026-12-24.md`
- `web/e2e-http/` `operation-after-changes.spec.ts`
- `web/e2e-team/` `review-waiting.spec.ts`, `second-check-switch.spec.ts`, `undo-keys.spec.ts`
- `web/e2e/` `undo-keys.spec.ts`
- `web/src/api/` `decisionCache.crosscheck.test.ts`
- `web/src/assistant/` `inspectionProgress.crosscheck.test.ts`
- `web/src/domain/` `ledgerFile.test.ts`, `ledgerFile.ts`, `resultOutcome.ts`, `reviewSteps.test.ts`, `reviewSteps.ts`
- `web/src/` `messages.crosscheck.test.ts`, `messages.deleted.ts`, `messages.designated.test.ts`, `messages.designated.ts`, `messages.papers.ts`, `messages.reviewleft.ts`, `messages.steps.ts`
- `web/src/screens/access/` `TrainingTimeNote.test.tsx`, `TrainingTimeNote.tsx`
- `web/src/screens/inspection/` `ReviewWaits.tsx`, `reviewTally.test.tsx`, `reviewTally.ts`, `useDecisions.crosscheck.test.ts`, `useReviewSteps.ts`
- `web/src/screens/operation/` `PartialTrends.test.tsx`, `TrendsSummary.test.tsx`, `useOperatingModel.ts`
- `web/src/screens/result/` `PassProgress.crosscheck.test.tsx`

## 실행 결과

### 개발 서버 백엔드

- mvr에서 최초 병합본 `b5fbd3a90`의 22개 파일을 한 프로세스로 실행했다. 1,626건 통과, 42건 예상 실패, 3건 실패, 건너뜀 0건이다. 그 전 `-n 4` 시도는 시험용 인터프리터가 이 옵션을 지원하지 않아 수집 전에 끝났다. 실패 세 건을 같은 커밋의 백엔드에서 `-p no:mv_free_apps`로 각각 다시 실행해 같은 세 실패를 확인했다.
  - `backend/tests/test_crosscheck_resultcounts_2026_12_22.py::test_pace_excludes_the_whole_ineligible_part`
  - `backend/tests/test_crosscheck_resultcounts_2026_12_22.py::test_pace_uses_the_receipt_boundary`
  - `backend/tests/test_field_evidence.py::test_a_deleted_run_whose_passes_wait_for_a_second_person_names_that_cause`
- 앞 두 건에서 자동 합격 예상 속도에 들어가지 않을 부품이 1개 들어갔다. `8351f1a8c`와 `1873d0f50`에서 저장 집계를 고쳤다. 마지막 건의 시험 자료가 프로젝트 장부의 상위 폴더에 따로 저장됐다. `a3711588f`에서 실제로 읽는 장부를 쓰게 고쳤다.
- 처음 읽은 파일은 아래와 같다. 이후 묶음도 같은 경로의 파일이며 중복 실행한 결과를 합산하지 않았다.

```
review_counts crosscheck_resultcounts_2026_12_22 field_evidence field_tally_2026_12_24 pass_progress v2_operation_trends evaluation_sheets evaluation_sheet_basis crosscheck_evalsheet_2026_12_22 crosscheck_existing_evalsheet_2026_12_22 evaluation_proves_its_photos_2026_12_25 one_verdict_at_every_exit open_totals_2026_12_23 reading_accuracy_rounding missed_count_surfaces home_retrain inspection_runs evidence_outlook api_v2_report_cover api_v2_reports assistant_trends count_of_both_sides_2026_12_25
```

- mvr `5d8aaf968`에서 4개 프로세스로 아래 18개 파일과 앞서 실패한 삭제 검사 한 건을 실행했다. API 설명을 각 프로세스에서 한 번 만들어 쓰는 개발용 실행이었다. 771건 통과, 20건 예상 실패, 4건 실패, 건너뜀 0건이다. S334와 첫 묶음에서 실패했던 예상 속도 두 건은 통과했다.
  - 103건 통과, 예상 실패 1건, 실패 3건 — `papers_first_page_2026_12_24`, `a_report_is_one_moment_2026_12_25`, `api_v2`, `assistant_collection_pages`
  - 328건 통과, 예상 실패 1건, 실패 1건 — `pass_progress`, `crosscheck_resultcounts_2026_12_22`, `review_counts`, `field_tally_2026_12_24`, `v2_operation_trends`, `one_project_stops_no_start_2026_12_23`
  - 164건 통과 — `api_v2_reports`, `api_v2_report_cover`, `evaluation_sheets`
  - 176건 통과, 예상 실패 18건 — `unclear_answers_hold_2026_12_25`, `rejected_picture_elsewhere_2026_12_25`, `waiting_pass_outputs_2026_12_22`, `waiting_passes_have_a_place_2026_12_25`, `settled_agreement_2026_12_23`와 S334 한 건
- 실패한 사례는 아래와 같다.
  - `backend/tests/test_papers_first_page_2026_12_24.py::test_a_pass_of_the_released_version_stood_until_the_next_row[frozen]`
  - `backend/tests/test_papers_first_page_2026_12_24.py::test_the_evaluation_sheet_says_how_many_good_photos_are_of_a_deleted_inspection`
  - `backend/tests/test_papers_first_page_2026_12_24.py::test_an_answer_of_the_second_check_list_shows_the_verdict_it_disagrees_with`
  - `backend/tests/test_pass_progress.py::test_an_unreadable_sample_is_not_a_confirmed_part`
- `b459c5f6d`에서 읽지 못하는 배정은 같은 부품을 찾는 데만 남기고 예상 속도를 재는 첫 시각에서 뺐다. 5일 전 배정이 손상돼 있고 온전한 첫 배정이 하루 전인 경우다. `b40eb0844`에서 이전 버전의 판정은 그때 저장한 내용 전체로, 현재 버전의 판정은 이력이 온전한 평가표 시험 자료로 만들었다. 첫 판정을 가리는 설정에서 검사자에게는 두 번째 확인도 보통 재검으로 보인다. 두 사람 확인 목록에 답하는 시험은 그 목록을 볼 수 있는 역할로 실행했다. 권한과 판정 규칙은 바꾸지 않았다.
- mvr에서 네 실패를 같은 백엔드로 `-p no:mv_free_apps`를 주고 다시 실행해 네 건 모두 같은 실패를 확인했다.
- mvr `54cb0be56`에서 `papers_first_page_2026_12_24` 62건 통과, 2건 실패, `pass_progress` 30건 통과, 맨 처음 실패한 세 건도 통과했다. 합계 95건 통과, 2건 실패, 건너뜀 0건이다. 아래 두 건은 `-p no:mv_free_apps`에서도 실패했다.
  - `backend/tests/test_papers_first_page_2026_12_24.py::test_a_pass_of_the_released_version_stood_until_the_next_row[frozen]`
  - `backend/tests/test_papers_first_page_2026_12_24.py::test_the_evaluation_sheet_says_how_many_good_photos_are_of_a_deleted_inspection`
- 옛 형식의 합성 기록 한 곳에 새 형식의 행동 표시가 남아 있었다. 삭제한 검사와 대조할 두 장은 실제 사진이 없는 다른 검사의 기록이어서 근거가 부족했다. `57566ab31`에서 이전 형식의 중복 기록도 일치시키고, 남아 있는 두 장은 라인 기록으로 만들었다. mvr에서 세 가지 이전 버전 기록과 삭제한 검사의 네 건 모두 통과했다.
- mvr `99dead46b`에서 이미 본 파일과 보고서 표시를 참조하는 두 파일을 함께 실행했다. 266건 통과, 예상 실패 8건, 실패 13건, 건너뜀 0건이다. 13건 모두 `-p no:mv_free_apps`로 다시 실행해 같은 실패를 확인했다.
  - `papers_first_page_2026_12_24` 64건 통과
  - `pass_progress`, `api_v2_report_cover`, `every_page_answers_as_the_doors_2026_12_26` 102건 통과, 5건 실패
  - `api_v2_reports` 42건 통과
  - `secondcheck_undo_2026_12_24` 58건 통과, 8건 예상 실패, 8건 실패
- 실패한 사례 13건은 아래와 같다.
  - `backend/tests/test_api_v2_report_cover.py::test_sample_report_for_the_fake_adapter_is_current`
  - `backend/tests/test_every_page_answers_as_the_doors_2026_12_26.py::test_the_report_and_the_forecast_know_that_every_photo_is_asked[classifier]`
  - `backend/tests/test_every_page_answers_as_the_doors_2026_12_26.py::test_the_report_and_the_forecast_know_that_every_photo_is_asked[patch]`
  - `backend/tests/test_every_page_answers_as_the_doors_2026_12_26.py::test_the_report_and_the_forecast_of_a_project_without_a_good_label[classifier]`
  - `backend/tests/test_every_page_answers_as_the_doors_2026_12_26.py::test_the_report_and_the_forecast_of_a_project_without_a_good_label[patch]`
  - `backend/tests/test_secondcheck_undo_2026_12_24.py::test_a_record_written_with_an_action_nobody_can_read_is_no_pass_at_any_exit[agreed-newest]`
  - `backend/tests/test_secondcheck_undo_2026_12_24.py::test_a_record_written_with_an_action_nobody_can_read_is_no_pass_at_any_exit[agreed-older]`
  - `backend/tests/test_secondcheck_undo_2026_12_24.py::test_a_record_written_with_an_action_nobody_can_read_is_no_pass_at_any_exit[off-newest]`
  - `backend/tests/test_secondcheck_undo_2026_12_24.py::test_a_record_written_with_an_action_nobody_can_read_is_no_pass_at_any_exit[off-older]`
  - `backend/tests/test_secondcheck_undo_2026_12_24.py::test_an_inspection_calls_a_photo_with_an_action_nobody_can_read_a_recheck_everywhere[agreed-newest]`
  - `backend/tests/test_secondcheck_undo_2026_12_24.py::test_an_inspection_calls_a_photo_with_an_action_nobody_can_read_a_recheck_everywhere[agreed-older]`
  - `backend/tests/test_secondcheck_undo_2026_12_24.py::test_an_inspection_calls_a_photo_with_an_action_nobody_can_read_a_recheck_everywhere[off-newest]`
  - `backend/tests/test_secondcheck_undo_2026_12_24.py::test_an_inspection_calls_a_photo_with_an_action_nobody_can_read_a_recheck_everywhere[off-older]`
- `6daa90b34`에서 바뀐 인쇄 여백으로 예시 보고서를 다시 생성했다. `7cbb120c2`에서 양품 이름표가 없거나 달라진 두 모델의 50장 전부를 ‘평가 사진의 재검’ 아래서 검사했다. 장수와 미측정 조건은 그대로다.
- `2ec07d530`에서 손상된 행동 기록 때문에 보고서를 열 수 없던 문제를 고쳤다. 바로 앞의 판정과 그 이전 판정, 두 사람 확인을 끈 경우와 이미 동의한 경우 모두 보고서가 원본 문자열을 따로 해석하다 중단됐다. 이제 보고서의 이견, 재검이 된 합격과 접수 때 보류를 한 번 읽은 `photo_history.read_actions` 결과로 판단한다. 읽지 못한 행동을 이전 버전의 합격으로 간주하지 않는다. 그 행동을 읽는 파일과 `TakenBack._agreed`는 바꾸지 않았다. 첫 기록 손상, 깨진 문자열과 동작 종류가 없는 행동을 같은 검사에 섞어 세 사진 모두 재검이고 과거 합격으로 세지 않는 경우를 추가했다.
- mvr 재검사에서 위 13건과 추가한 사례 한 건, 기존 옛 형식 세 건을 합쳐 17건 통과, 실패와 건너뜀 0건이다.
- mvr `2ec07d530`의 위 6개 파일과 `a_report_is_one_moment_2026_12_25`을 합쳐 281건 통과, 예상 실패 8건, 실패 1건, 건너뜀 0건이다. 앞선 실패 13건은 모두 통과했다. 별도로 아래 사례가 재평가 직후 사진 3장이 바뀌었다고 잘못 표시해 실패했다.
  - `backend/tests/test_papers_first_page_2026_12_24.py::test_the_first_page_of_a_model_report_says_that_its_figures_are_of_the_training_time`
- 실패한 시험의 사진 6장을 직접 대조했다. 세 장은 완전히 같았고 나머지 세 장도 놓침 표시 `recordedMiss`만 달랐다. 학습 결과에 따라 이 표시가 없을 때에는 통과했던 경우다. 표시를 고정한 아래 시험을 추가했다. mvr에서 `-p no:mv_free_apps`로 위 원래 시험과 아래 시험 모두 같은 이유로 실패했다.
  - `backend/tests/test_papers_first_page_2026_12_24.py::test_a_recorded_miss_is_not_a_photo_edit_after_reevaluation`
- `8f08a5efa`에서 사진 변경 목록의 `model_manifests._training_input`으로 비교한 뒤 기존과 같이 배정만 바뀐 사진은 뺐다. 놓친 불량 1장은 여전히 1장으로 세고, 이름표나 파일을 실제로 바꾸면 변경 1장으로 세는 경우를 넣었다.
- mvr `8f08a5efa`에서 9개 파일 480건 통과, 예상 실패 1건, 실패와 건너뜀 0건이었다.
  - 66건 통과 — `papers_first_page_2026_12_24`
  - 95건 통과 — `api_v2_report_cover`, `api_v2_reports`
  - 151건 통과, 1건 예상 실패 — `review_counts`, `crosscheck_resultcounts_2026_12_22`, `pass_progress`, `v2_operation_trends`
  - 168건 통과 — `evaluation_sheet_basis`, `evaluation_sheets`
- mvr `53c2208c6`에서 호스팅 실행이 제외하는 `backend/tests/test_review_security_third*.py` 10개 파일을 실행했다. 첫 실행은 29건 통과, 예상 실패 2건, 실패 1건, 건너뜀 0건이다. 아래 한 건이 예상과 달리 통과해 엄격한 예상 실패 조건을 위반했다.
  - `backend/tests/test_review_security_third_2026_12_22.py::test_one_assistant_message_does_not_hold_the_server_loop` — XPASS(strict)
- 같은 커밋의 같은 시험만 실행하니 `-p no:mv_free_apps`에서 예상 실패 1건, 기본 설정에서도 예상 실패 1건이었다. 기준 `d2aca5db1`의 백엔드로 이 시험이 있는 파일을 실행하니 3건 통과, 같은 한 건 예상 실패였다. 플러그인 차이로 단정할 수 없어 실행 결과와 시험 이름을 통합 담당자에게 남겼다. 이 파일과 예상 실패 조건은 바꾸지 않았다.
- mvr에서 같은 10개 파일을 기본 설정으로 다시 실행한 결과는 29건 통과, 예상 실패 3건, 실패와 건너뜀 0건이다. 위 한 건은 이번에 예상 실패였다.

백엔드 파일 이름은 `backend/tests/test_<이름>.py`에서 공통 부분을 덜었다. 첫 병합 시험은 다음 병합과 겹쳤고, 서명 보고서와 되돌리기는 세 병합을 모두 넣은 뒤에 실행했다. 각 병합 직후의 전체 상태를 세 번 따로 검사하지는 않았다. 지정한 범위에 맞춰 집계·보고서·확인 관련 시험만 골랐다. 전체 백엔드는 실행하지 않았다.

### 생성과 웹 검사

- mvr에서 세 생성기를 실행했다. `a538f1a5a`에서 두 형식 파일에 `places`를 반영했다. 수정 후 mvr에서 `generate_api_types.py`, `generate_web_api_types.py`, `generate_assistant_coverage.py` 세 개 모두 `--check`를 통과했다. 마지막 코드 `53c2208c6`에서도 세 가지를 다시 확인해 모두 통과했다.
- mvr에서 웹 서식 검사가 `useDecisions.test.ts`의 닫히지 않은 시험 블록을 짚었다. `90a05b262`에서 두 시험 묶음을 독립시켰다. `5d8aaf968`은 네 파일의 서식만 정리했다. 변경한 브라우저 시험을 포함한 128개 파일에서 Prettier 검사와 웹 전체 타입 검사를 통과했다.

### 도우미와 팀 화면

- mvg assistant 51926168595에서 45건 통과, 1건 실패. `journey.spec.ts`의 ‘한 문장으로 모델을 만들고 사진을 판정하기까지, 승인·거절·취소·세션 만료 포함’이 예전 ‘재검 대기’를 찾았다. `a5908edec`에서 장수와 상태, 답변에 있는 세 표현을 실제 ‘확인 대기’로 맞췄다. 51928814168에서 46건 통과.
- mvg team 51927971347에서 17건 통과, 3건 실패. `1fa3153d5`에서 아래 세 경우를 맞췄다. 사진을 확인하는 절차와 단추가 열리는 조건을 바꾸지 않았다.
  - `second-check-switch.spec.ts`의 ‘두 사람 확인을 켜기 전에 재검이 되는 합격 중 삭제한 검사의 합격은 확인할 수 없다고 말한다’는 사진을 열지 않은 채 합격을 보냈다. 먼저 해당 계정으로 사진을 열고 기다린다. HTTP의 `operation-after-changes`도 같은 절차를 따른다.
  - `second-check-undo.spec.ts`의 ‘두 번째 확인과 이견 정리의 합격은 한 번 더 묻고, 기록한 답을 알리고, 되돌릴 수 있다’는 두 번째 확인을 본인이 할 수 없는 이유까지 표시하는 새 문장으로 대조한다.
  - `second-check.spec.ts`의 ‘두 사람 확인: 검사 사진을 단축키로 한 장씩 이어서 확인하고, 다 보면 오늘로 돌아간다’는 상태 옆에 이유가 따라오는 셀을 빠뜨렸다. 첫 단어가 ‘확인 대기’이고 뒤에 구분 기호가 오거나 셀이 끝나는 경우만 센다.
- mvg team 51929744943에서 19건 통과, 1건 실패. 같은 `second-check-undo.spec.ts`의 ‘두 번째 확인과 이견 정리의 합격은 한 번 더 묻고, 기록한 답을 알리고, 되돌릴 수 있다’에서 새 단계가 원래 모델 판정 `verdict`를 이견 정리의 불합격으로 기대했다. `5b76491cc`에서 현재 판정 `decision`을 확인하도록 고쳤다. mvg team 51930873868에서 그 파일 1건 통과. 재검 목록이 빈 상태와 불합격 목록이 도착한 뒤 모두 정리가 보였고 Z로 되돌린 뒤 이견 정리 양식과 재검을 다시 확인했다.
- 팀 화면은 `undo-keys`, `review-waiting`, `second-check-switch`, `second-check-undo`, `second-check`, `line-review`, `roles`, `team`을 실행했다. 도우미는 전부 실행했다.

### 웹 단위 시험

- mvg web 51931318821은 단위 시험 2,797건 통과, 3건 실패로 빌드 전에 멈췄다. `94e118c51`에서 다음 시험이 찾는 ‘확인 대기’의 문구와 현재 재검 수를 맞췄다.
  - `src/screens/access/waitingRun.test.tsx`의 ‘담당자의 검사 화면 > 다른 의견이나 확인할 수 없는 기록으로 보류한 합격만 남은 검사도 마쳤다고 하지 않는다’
  - 같은 파일의 ‘검사자의 검사 화면 > 다른 의견이나 확인할 수 없는 기록으로 보류한 합격만 남은 검사도 마쳤다고 하지 않는다’
  - `src/screens/inspection/rejectOnlyPhoto.test.tsx`의 ‘해석할 수 없는 항목이 있는 사진 > 목록이 재검으로 보이는 동안 머리글이 남은 재검이 없다고 말하지 않는다’
- mvg web 51931793431은 마지막 파일의 서식 검사에서 멈췄다. `54cb0be56`에서 해당 줄을 정리했다.
- mvg web 51932222633에서 300개 파일 2,800건 모두 통과했다. 타입 검사, 린트, 서식 검사, 빌드도 통과했다. 실패와 건너뜀은 없다.

- 추가한 내려받기 시험에서 `downloads.spec.ts:82`의 확장자에 빈 값이 올 수 있다고 mvr 타입 검사와 mvg web 51944061494에서 지적했다. 후자는 단위 시험 자체는 300개 파일 2,800건 통과했지만, 소스 타입 오류 1건으로 타입 검사·단위 시험 단계·빌드가 실패했다. `53c2208c6`에서 마지막 점 다음의 문자열을 읽도록 고쳤다.
- mvg web 51944478902는 `53c2208c6`에서 타입 검사, 린트, 서식 검사, 단위 시험과 빌드를 통과했다. 300개 파일 2,800건 통과, 실패와 건너뜀 0건이다.

### 브라우저 시험

- mvg browser 51932645620에서 213건 통과, 14건 실패, 4건 오류, 건너뜀 0건이다. 아래 18건은 전부 `undo-keys.spec.ts`다. `469585f57`에서 ‘확인 대기’ 표기와 서버 입력 폴더를 먼저 고르는 순서를 맞췄다.
  - 실패 · undo-keys.spec.ts :: 1366x768 › Z로 되돌리면 그 사진이 열리고, 바로 누른 키는 아무 사진에도 기록되지 않는다
  - 실패 · undo-keys.spec.ts :: 1366x768 › 방금 확정 줄의 단추로 되돌리면 그 사진이 열리고, 바로 누른 키는 아무 사진에도 기록되지 않는다
  - 실패 · undo-keys.spec.ts :: 1366x768 › 이전은 방금 판정한 사진을 읽기만 하도록 열고, 다음은 떠나온 사진에서 끝난다
  - 실패 · undo-keys.spec.ts :: 1366x768 › 이전이나 다음을 누르자마자 누른 확정 키는 연 사진에도 떠난 사진에도 기록되지 않는다
  - 실패 · undo-keys.spec.ts :: 1366x768 › Z를 150 ms 간격으로 두 번 눌러도 한 장만 되돌리고 그 사진에 머문다
  - 실패 · undo-keys.spec.ts :: 1366x768 › 되돌리기 단추를 250 ms 간격으로 두 번 클릭 눌러도 한 장만 되돌리고 그 사진에 머문다
  - 실패 · undo-keys.spec.ts :: 1366x768 › 되돌리기 단추에서 Enter를 1초 동안 눌러도 한 장만 되돌리고 그 사진에 머문다
  - 오류 · undo-keys.spec.ts :: 1366x768 › 되돌린 뒤 남은 여덟 장은 되돌린 사진부터 정해진 순서로 열리고 하나씩 기록된다
  - 오류 · undo-keys.spec.ts :: 1366x768 › 두 사람 확인: 되돌린 답의 사진이 열리고, 바로 누른 키는 어느 사진에도 답하지 않는다
  - 실패 · undo-keys.spec.ts :: 1920x1080 › Z로 되돌리면 그 사진이 열리고, 바로 누른 키는 아무 사진에도 기록되지 않는다
  - 실패 · undo-keys.spec.ts :: 1920x1080 › 방금 확정 줄의 단추로 되돌리면 그 사진이 열리고, 바로 누른 키는 아무 사진에도 기록되지 않는다
  - 실패 · undo-keys.spec.ts :: 1920x1080 › 이전은 방금 판정한 사진을 읽기만 하도록 열고, 다음은 떠나온 사진에서 끝난다
  - 실패 · undo-keys.spec.ts :: 1920x1080 › 이전이나 다음을 누르자마자 누른 확정 키는 연 사진에도 떠난 사진에도 기록되지 않는다
  - 실패 · undo-keys.spec.ts :: 1920x1080 › Z를 150 ms 간격으로 두 번 눌러도 한 장만 되돌리고 그 사진에 머문다
  - 실패 · undo-keys.spec.ts :: 1920x1080 › 되돌리기 단추를 250 ms 간격으로 두 번 클릭 눌러도 한 장만 되돌리고 그 사진에 머문다
  - 실패 · undo-keys.spec.ts :: 1920x1080 › 되돌리기 단추에서 Enter를 1초 동안 눌러도 한 장만 되돌리고 그 사진에 머문다
  - 오류 · undo-keys.spec.ts :: 1920x1080 › 되돌린 뒤 남은 여덟 장은 되돌린 사진부터 정해진 순서로 열리고 하나씩 기록된다
  - 오류 · undo-keys.spec.ts :: 1920x1080 › 두 사람 확인: 되돌린 답의 사진이 열리고, 바로 누른 키는 어느 사진에도 답하지 않는다

- mvr `99dead46b` 가상 백엔드에서 231건 통과, 실패와 건너뜀 0건이다. 두 해상도에서 앞선 18건을 포함해 전부 통과했다. `web/e2e`에서 실행한 20개 파일의 이름은 아래와 같다. 이름 끝의 `.spec.ts`는 생략했다.

```
apply undo-keys review-state review-steady review-dwell today operation trends line help-report result-decision result-fixes result-notices evidence adopt assistant-local contracts explanation project-access smoke
```

- mvr `99dead46b` 팀 서버에서 위 8개 파일을 다시 검사했다. 20건 통과, 실패와 건너뜀 0건이다. 같은 파일 8개의 서식 검사도 통과했다. 두 화면 크기에서 대기 7장 중 3장이 두 번째 확인을 기다릴 때 ‘이전’으로 돌아가 보니 합격·불합격 단추가 모두 잠겼고, 지금 재검이라는 안내와 Z 단추가 보였다. 저장 중 Z를 누른 화면에는 확인 대기 2장과 판정 1장 저장 중이 따로 보였고, 저장된 뒤 다시 누르라는 안내가 나왔다.
- 실제 백엔드의 `web/e2e-http`에서 고른 21개 파일은 아래와 같다.

```
apply review-state operation operation-after-changes operation-review-order operation-samples pass-progress report-cover today-single today-aggregate trends evaluation-sheet evaluation-figures result-line result-fixes result-correction field journey lifecycle line storage-refusal
```

- mvg http 51933940124에서 93건 통과, 1건 실패, 2건 오류, 1건 건너뜀이다.
  - 실패 · operation.spec.ts :: 운영 모델: 지정하지 않으면 실시간 검사가 막히고, 경고를 보고 사유와 함께 지정하면 이력에 남는다
  - 오류 · pass-progress.spec.ts :: 남은 조건과 예상값을 서버의 수 그대로 보이고, 조건을 채우면 남은 조건을 말하지 않는다
  - 오류 · pass-progress.spec.ts :: 불량 부품이 모자라면 예상 시점을 자료 부족으로 표시한다
- `a572df7d0`에서 첫날 기준 맞춤의 시험 자료를 고쳤다. 운영 모델 지정 이력만 있는 시험 자료로는 지정한 모델의 파일을 대조할 수 없었다. 실제 지정처럼 자료를 만들 때 모델 파일의 식별값도 함께 저장한다. 기존의 지정 여부 검사와 불량 부품 97개 중 20개, 남은 77개 조건을 유지했다.
- mvg http 51937850043에서 `pass-progress`, `operation`, `calibration`, `downloads` 22건 통과, 3건 실패, 오류와 건너뜀 0건이다. 자동 합격까지 남은 조건을 검증하는 세 건은 모두 통과했다. 시험 자료를 함께 쓰는 두 파일에서 예전 내려받기 이름을 기대했다.
  - 실패 · calibration.spec.ts :: 결정 기록에서 연결이 끊겨도 같은 순서와 쪽으로 다시 불러온다
  - 실패 · downloads.spec.ts :: 결정 기록 파일 둘: 거절한 이유와 큰 파일
  - 실패 · operation.spec.ts :: 운영 모델: 지정하지 않으면 실시간 검사가 막히고, 경고를 보고 사유와 함께 지정하면 이력에 남는다
- `01fce9e74`에서 결정 기록의 CSV와 JSON 줄 파일에 실제 프로젝트 이름, 전체 기간, 저장 시각과 확장자가 들어가는지 검사한다. 거절 사유와 파일 크기, 행 순서 검사는 유지했다.
- mvg http 51940168036에서 같은 네 파일 23건 통과, 2건 실패, 오류와 건너뜀 0건이다. 첫날 기준 맞춤과 큰 파일 두 건 모두 통과했다.
  - 실패 · operation.spec.ts :: 운영 모델: 지정하지 않으면 실시간 검사가 막히고, 경고를 보고 사유와 함께 지정하면 이력에 남는다
  - 실패 · operation.spec.ts :: 후보의 지정 검토와 비교가 별도 시험 사진을 사용하기 전에 알리고 취소할 수 있다
- `5195ff37b`에서 지정 전 운영 현황에서 이름이 정확히 ‘상태’인 영역이 없는지 검사했다. 이 단계 다음에 검색 결과 한 건을 받은 알림도 예전 파일명을 기대했다. `cb6c3e0de`에서 운영 모델 시험과 관리자 화면 두 시험의 알림을 실제 검색 파일 이름과 대조했다. 별도 시험 사진 확인 사례는 후보가 두 개여야 하는 시작 조건에서 중단됐다. 같은 경우가 앞의 두 mvg 실행과 개발 서버에서는 통과해 학습이나 후보 선택 규칙은 바꾸지 않았다.
- mvr `8f08a5efa`의 실제 백엔드 21개 파일은 92건 통과, 5건 실패, 건너뜀 0건이다. 호스팅에서 빠지는 이상 영역 학습도 여기서는 통과했다. 첫날 기준 맞춤 자료를 고치기 전에 시작한 실행이다.
  - 실패 · e2e-http/journey.spec.ts :: 양품/불량 분류: 폴더를 올려 모델을 학습하고 결과를 보고 새 사진을 판정한다
  - 실패 · e2e-http/line.spec.ts :: 실시간 검사를 시작해 사진이 들어오는 대로 판정하고, 일시 정지·재개·중지하며, 결정 기록과 통보 주소를 서버 값과 맞춰 본다
  - 실패 · e2e-http/operation.spec.ts :: 운영 모델: 지정하지 않으면 실시간 검사가 막히고, 경고를 보고 사유와 함께 지정하면 이력에 남는다
  - 실패 · e2e-http/pass-progress.spec.ts :: 남은 조건과 예상값을 서버의 수 그대로 보이고, 조건을 채우면 남은 조건을 말하지 않는다
  - 실패 · e2e-http/pass-progress.spec.ts :: 불량 부품이 모자라면 예상 시점을 자료 부족으로 표시한다
- 자동 합격을 여는 두 경우는 위와 같은 시험 자료 문제다. 양품·불량 분류 여정은 학습 뒤 결과 화면 대기 시간이 지났다. 라인 통보를 끄는 도중 백업 기한 초과 알림으로 전송 대기열이 바뀌어 서버가 요청을 거절했다. 운영 모델 미지정 안내는 같은 경고가 생겨 상태 영역에도 나왔다. 두 경우 모두 실패한 시험의 화면 기록으로 확인했다. `84c66a5a2`에서는 미지정 안내 안에 있는 단추를 확인하고 운영 현황 응답이 백업 기한 초과이면 상태 영역의 경고와 미지정을 모두 검사한다. 경고가 없으면 이전처럼 상태 영역이 없어야 한다. 전송 조건과 알림은 그대로 두었다.
- mvr에서 서식을 확인한 추가 파일 9개는 가상 화면의 `sf-admin`, 실제 백엔드의 `operation`, `sf-admin`, `calibration`, `downloads`, `pass-progress`, `line`, `journey`, `site-helpers.ts`다. 모두 통과했다.
- mvg http 51942540646에서 `operation`과 `sf-admin` 7건 통과, 1건 실패, 오류와 건너뜀 0건이다. 후보 비교는 통과했다. 백업 경고를 따로 대조하기 전인 `cb6c3e0de`에서 미지정 안내를 고르는 같은 문제가 남았다.
  - 실패 · operation.spec.ts :: 운영 모델: 지정하지 않으면 실시간 검사가 막히고, 경고를 보고 사유와 함께 지정하면 이력에 남는다
- mvr `84c66a5a2`에서 10건 통과, 1건 실패, 건너뜀 0건이다. 첫날 기준 맞춤과 큰 파일에서 첫 사례 한 건씩, 운영 모델 지정과 라인 실시간 검사 각 한 건, `pass-progress` 세 건과 `sf-admin` 네 건을 실행했다. 운영 모델 지정은 검색 파일 알림과 마감한 기록을 포함해 통과했다. 라인 통보 끄기는 다시 실패했다.
  - 실패 · e2e-http/line.spec.ts :: 실시간 검사를 시작해 사진이 들어오는 대로 판정하고, 일시 정지·재개·중지하며, 결정 기록과 통보 주소를 서버 값과 맞춰 본다
- mvr `84c66a5a2`에서 시간 초과가 났던 `journey.spec.ts` 양품·불량 분류 한 건을 별도로 실행해 통과했다. 학습 코드와 시간 제한은 바꾸지 않았다.
- `1d4946ae5`에서 시험 전송 뒤 같은 프로젝트와 수신 주소를 다시 확인하고 최신 전송 대기 건수로 통보 끄기를 확인한다. mvr에서 `line.spec.ts` 1건 통과, 실패와 건너뜀 0건이다. 이 시점에 21개 파일에서 처음 실패한 다섯 사례를 모두 통과했다. 한 번의 실행에서 97건 전부를 통과한 결과로 합산하지 않았다.
- mvr에서 관리자 화면의 추가 시험을 시작할 때 웹 빌드가 앞서 적은 확장자 타입 오류로 중단됐다. `53c2208c6`에서 고친 뒤 mvr 서식 검사 9개 파일과 가상 화면의 `sf-admin.spec.ts` 4건 모두 통과했다. 실패와 건너뜀은 없다.
- 마지막으로 mvr `53c2208c6`에서 실제 백엔드로 13건을 함께 실행해 13건 통과, 실패와 건너뜀 0건을 확인했다. 앞선 11건과 양품·불량 분류 여정, 별도 시험 사진이 있는 후보 비교를 묶었다. 앞에서 실패한 다섯 경우가 모두 포함된다.

### 두 크기에서 본 화면

개발 서버의 실제 백엔드와 CPU 학습으로 만든 합성 사진을 사용했다. mvr의 임시 브라우저 시험 1건이 통과했다. 1366×768과 1920×1080에서 각각 원래 크기로 보았다. 아래는 같은 날 같은 검사에 대한 관찰이다. 캡처는 저장소 밖에 두었다.

- 불합격으로 한 장을 확정한 뒤 ‘이전’으로 열었다. 확인 대기 5장, 현재 위치는 재검·불합격 목록의 6/6이고 확정 단추가 잠겼다. Z 뒤 1/6으로 돌아와 대기 6장이 됐다. 사진에 과거 불합격 기록이 있음을 알렸다. 낮은 화면은 오른쪽 아래 되돌리기 단추를 보려면 내려야 한다. 되돌린 직후 알림이 잠시 단축키 설명을 가린다. 확정 단추와 남은 수는 보였다.
- 다시 판정한 뒤 오늘의 재검은 2장이다. 화면 상단 보류 안내와 재검 확인에 있는 같은 2장을 더하지 않는다. 오늘 요약만 응답을 바꿔 본 세 경우도 확인했다. 한 쪽에서 집계하지 못한 프로젝트를 다른 쪽에서 세면 중복 경고가 사라진다. 집계하지 못한 프로젝트만 있을 때는 제외 안내와 자동 합격 상태 미확인이 보이고, 따로 조회한 재검 목록에는 2장이 남아 있다. 조회가 실패하면 다시 불러오기와 합격 허용으로 판단하지 말라는 안내가 나온다.
- 검사 상세, 운영 현황, 운영 추이와 현장 검사 보고서에서 처리한 사진 6장 중 합격 3장, 불합격 1장, 확인 대기 2장이 맞았다. 확정분 수율은 3/4로 75.0%다. 대기 비율은 2/6으로 33.3%다. 처음에는 6장을 전부 재검에 보냈으므로 재검률은 100.0%다. 운영 현황과 추이 모두 분모가 보인다. 짧은 화면에서는 추이의 막대와 보고서의 두 번째 그림 하단을 보려면 내려야 한다.
- 결과 확인에서 시험 사진은 불량 3장과 양품 3장을 다 맞혔다. 현장에선 모델이 합격으로 본 불량 부품 1개 중 1개를 사람이 잡았다. 현장에서는 자동 합격을 보류했고 시험 수치 옆에 현장 놓침이 따로 보였다. 보고서의 ‘놓친 불량 정정’ 0장은 이미 자동 합격한 사진을 불합격으로 고친 횟수다. 이 사진은 처음부터 재검을 거쳐 ‘재검 → 불합격’ 1장에 들어갔다.
- 평가 수치가 없는 모델의 표지에서 평가 사진 8장과 변경 1장, 성능 미측정, 자동 합격 보류, 서명란을 확인했다. 나타나지 않는 점수를 비교하는 문장은 없었다.
- 모든 조건을 합성한 현장 검사 표지는 처음에 두 쪽으로 갈렸다. mvr 임시 시험 `print.spec.ts › A4 첫 장` 1건 실패. 인쇄 여백을 세 방식으로 바꿔 본 시험 1건 통과 후 `99dead46b`에서 긴 표지의 열 너비와 행 간격, 서명 칸 높이만 조정했다. 글자 크기는 유지했다. 최종 mvr 인쇄 시험 1건 통과. 부하 9.07에서 인쇄 영역 1,024픽셀 중 현장 978.1픽셀, 모델 749.2픽셀이었다. PDF의 표지만 각 1쪽, 상세 포함 각 2쪽이었다. 긴 표지에도 현재 검사 영역, 두 사람 확인 답, 여덟 가지 주의, 작성·검토·승인란이 모두 보였다. 브라우저 시험에도 실제 표지에 이력 항목을 추가해 PDF 쪽 수를 검사하는 경우를 넣었다. 실물 프린터와 모든 자유 입력 길이를 확인하지는 않았다.

### 개발 서버의 10만 건 측정

mvr로 합성 검사 한 건의 장부에 확인한 불합격 80,000건과 사람이 합격으로 판정한 20,000건을 넣었다. 10만 장 모두 별도 부품이었다. 부품 집계와 원기록 재계산을 대조하고, 두 사람 확인을 켠 상태에서 같은 검사를 삭제한 경우의 대기 수를 따로 읽었다. 시험 대기열 밖에서 동기식으로 실행한 한 프로세스의 함수별 경과 시간이다. 브라우저나 전송 시간, 장부를 만드는 시간은 포함하지 않는다. 부하는 각 측정 직전 개발 서버의 1분 평균이다.

| 계산 | 부하 | 밀리초, 실행 순서 | 확인한 값 |
| --- | ---: | --- | --- |
| 예상 속도에 넣을 부품, 저장 집계 | 8.58 | 84.4 / 74.3 / 75.0 | 80,000개 |
| 같은 부품, 원기록 재계산 | 8.58 | 4,974.5 | 80,000개, 시작 시각도 같음 |
| 삭제한 사진 | 8.54 | 13.7 / 13.2 / 12.9 | 100,000장 |
| 삭제한 검사에서 확인 대기 | 8.54 | 896.6 / 885.5 / 873.7 | 전체와 선택 기간 각각 20,000장 |
| 삭제한 검사에서 두 번째 확인 대기 | 8.33 | 1,046.0 / 1,045.4 / 1,046.7 | 20,000장 |
| 운영 추이의 합격 보류 | 8.33 | 874.7 / 880.6 / 879.9 | 20,000장 |

진행표는 저장 집계를 먼저 쓴다. 집계가 없어 원기록을 다시 읽으면 약 5초가 걸렸다. 삭제한 검사에서도 두 번째 확인이 필요한 합격을 하나씩 대조하는 비용은 남는다.

mvr에서 보고서가 읽는 합성 판정 이력 100,000건을 만들었다. 두 사람 확인을 켜고 동의가 없는 상태에서 그중 1,000건은 행동 기록을 읽을 수 없게 했다. 개발 서버 부하 6.65, 대기열 밖 동기식 한 프로세스에서 이력 판독은 301.1 / 308.6 / 306.2밀리초, 이 판독과 표지의 이견·접수 보류·과거 합격 계산까지 487.0 / 500.7 / 493.9밀리초였다. 1,000건을 모두 읽기 불가로 구분했고 과거 합격 수는 0장이었다. HTML·통합 문서 생성 및 사진 전송을 포함한 전체 시간은 재지 않았다.

### 정리와 확인하지 않은 범위

- 세 승인 커밋이 모두 이력에 들어 있고, 병합 커밋의 두 번째 부모는 차례로 `d1a1766a1`, `4003b71f5`, `0cd99977f`다. 지정한 다섯 판정 파일은 기준과 차이가 없다.
- 실행을 모두 마친 뒤 개발 서버에서 이 작업 사본과 임시 폴더를 사용하는 프로세스 목록이 비어 있었다. 임시 화면에 쓴 포트 세 곳에도 열린 서버가 없었다. 추가로 중지할 프로세스가 없어 `mvr --drop`으로 사본과 임시 폴더를 지웠다. 캡처와 임시 시험은 커밋에 넣지 않았다.
- 전체 백엔드, 관련 없는 브라우저 화면, 설치본과 실제 생산 환경, 실제 장비 출력은 확인하지 않았다. 같은 결과를 여러 묶음에서 중복해 검증했으므로 통과 수를 합하지 않았다. 호스팅에서 생략한 시험과 한 번 나온 엄격한 예상 실패의 변동은 위에 적었다. 이 보고서를 추가하는 문서 전용 커밋에는 시험을 다시 실행하지 않았다.

## 뒤에 합칠 때

- 서명 보고서 M1은 통합 담당자가 맡는다. `TakenBack._agreed`는 승인본대로 두었다. 동의 뒤 철회한 기록도 과거 합격 수에서 보도록 `undone_answers`와 시험을 이어야 한다.
- rc-explain-1, fx-evalinput-1, fx-evalsplit-1에서 `_unproven_model`이 들어오면 조기 반환 전에 학습 후 변경을 읽어야 한다. 첫 장을 바꿔 그린 뒤에도 없는 수치를 설명하지 않는지 다시 본다. S321의 영역 분할·이상 영역·패치 결과는 후속이다.
- fx-lowwindow-1은 `entry/fx-undokeys-1.with-fx-lowwindow-1.patch`의 새 판으로 `SecondInspectionCheck.tsx`와 `ReviewMode.tsx`를 대조한다. 사진이 완전히 가린 때와 일부만 보일 때, 되돌리기 안내와 0.4초 간격을 두 크기에서 확인한다. 두 `undo-keys`와 `same-place`, `low-window`, `second-check`를 다시 실행한다. fx-stagepages-1, fx-secondlabel-1에서는 위치와 두 번째 확인 안내를 함께 본다.
- fx-sitetime-1은 fx-sitezone-1과 함께 S340을 확인한다. rc-drift-1, rc-astra-1, ft-upgradecmp-1, fx-deploy-1, au-copy-1, lk-series-1은 이 작업에 넣지 않았다. 특히 사진 변경의 뜻이 달라지면 본문 표와 표지가 같은 사진 묶음을 읽는지, 보류를 다르게 적지 않는지 다시 본다. 평가표와 사진 원본 저장 항목은 이미 백업 목록에 있다.
- R95는 삭제한 검사 장부를 요청 때마다 읽는 비용이다. S357, S358과 함께 후속으로 남겼다. 운영 모델을 해제한 때의 이전 모델 안내와 삭제 검사에서 여러 보류 사유가 겹치는 경우도 이번에는 바꾸지 않았다. 전체 백엔드 시험은 통합 담당자가 실행한다.
