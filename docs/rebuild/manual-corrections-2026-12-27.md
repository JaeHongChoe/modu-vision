# 사용 설명서 교정 · 2026-12-27

제품 기준 `4b5a7e79e`. 대조표의 71건 중 제안의 뜻을 채택한 항목은 63건, 조건이나 설명 위치를 조정한 항목은 8건, 원문을 유지한 항목은 0건입니다. MAJOR 17건을 먼저 반영했습니다. 두 사람의 판정에 관한 문장은 제외했습니다.

## 대조표 순서별 확인

번호는 원본 TSV의 행입니다. 서버 파일은 `backend/api/v2/`, 화면 파일은 `web/src/`, 시운전 파일은 `integrations/gateway/` 기준입니다. ‘채택’에는 문체와 길이만 다듬은 경우도 포함합니다.

| 번호 | 쪽 | 심각도 | 처리 | 확인한 코드 |
| ---: | --- | --- | --- | --- |
| 1 | auto-pass.md | MAJOR | 채택 | `inspection_region.py hidden, HIDDEN_REASON` |
| 2 | auto-pass.md | MEDIUM | 수정 | `designation.py stored_pass_facts, classification_assessment.py read` |
| 3 | auto-pass.md | MEDIUM | 채택 | `designation.py save_pass_criterion, inspection_region.py check_approval` |
| 4 | auto-pass.md | MEDIUM | 채택 | `designation.py pass_criterion, has_misses` |
| 5 | auto-pass.md | MINOR | 채택 | `field_evidence.py assign` |
| 6 | auto-pass.md | MEDIUM | 수정 | `field_evidence.py _matching_bundles` |
| 7 | auto-pass.md | MAJOR | 채택 | `routing_forecast.py forecast, domain/resultDecision.ts reviewLoad` |
| 8 | auto-pass.md | MEDIUM | 채택 | `screens/result/PassEvidence.tsx notice.photo, linePhotoUrl` |
| 9 | auto-pass.md | MEDIUM | 채택 | `field_evidence.py configuration, reentry_facts` |
| 10 | auto-pass.md | MEDIUM | 채택 | `field_evidence.py permission, sequential_gate.py needed` |
| 11 | auto-pass.md | MEDIUM | 수정 | `screens/operation/CalibrationPanel.tsx unreviewed, messages.calibration.ts rowGoodShare` |
| 12 | auto-pass.md | MAJOR | 채택 | `calibration.py fit_pass, proposal` |
| 13 | auto-pass.md | MEDIUM | 채택 | `calibration.py confirmed_rows, conflicting_confirmations` |
| 14 | auto-pass.md | MEDIUM | 채택 | `calibration.py proposal, region_hidden` |
| 15 | limits.md | MEDIUM | 채택 | `training_options.py starts_from_file, designation.py needs_pretrained_file` |
| 16 | limits.md | MAJOR | 채택 | `anomaly.py score_decision, field_evidence.py route` |
| 17 | limits.md | MAJOR | 채택 | `anomaly.py capture_fault, messages.ts suspected_capture_fault` |
| 18 | limits.md | MEDIUM | 채택 | `line_inference.py take_request, _slot.acquire` |
| 19 | evaluation-sheet.md | MEDIUM | 채택 | `evaluation_sheets.py MAX_RECORDS, chosen` |
| 20 | evaluation-sheet.md | MEDIUM | 채택 | `evaluation_sheets.py create_evaluation_sheet, require_unchanged` |
| 21 | evaluation-sheet.md | MEDIUM | 채택 | `evaluation_sheets.py classify, missed_parts` |
| 22 | evaluation-sheet.md | MEDIUM | 수정 | `evaluation_sheets.py review_time, visibleMs` |
| 23 | evaluation-sheet.md | MAJOR | 채택 | `evaluation_sheets.py safety_stop, field_evidence.py model_stop` |
| 24 | evaluation-sheet.md | MEDIUM | 수정 | `evaluation_sheets.py others, report_evaluation.py outside` |
| 25 | evaluation-sheet.md | MEDIUM | 채택 | `evaluation_sheets.py load, DAMAGED` |
| 26 | quality.md | MINOR | 채택 | `domain/zoom.ts needsDetail` |
| 27 | quality.md | MEDIUM | 채택 | `backend/engine/ocr_calibration.py calibrate` |
| 28 | quality.md | MEDIUM | 채택 | `domain/reviewedState.ts reviewedAfter, screens/data/DetectionEditor.tsx recordAccepted` |
| 29 | quality.md | MEDIUM | 채택 | `label_drafts.py confirmed_photos, check_examples` |
| 30 | quality.md | MEDIUM | 채택 | `assistant/settingsApproval.ts requested, messages.assistantLocal.ts unchanged` |
| 31 | quality.md | MAJOR | 채택 | `inspection.py review_region, verdicts.py REGION_DEFECT` |
| 32 | quality.md | MEDIUM | 채택 | `inspection_region.py set_inspection_region, HISTORY_LIMIT` |
| 33 | quality.md | MINOR | 채택 | `inspection.py header.append, manualPhrases.test.ts FROM_SERVER` |
| 34 | quality.md | MINOR | 채택 | `training_cost.py WARN_TILES, WARN_TRAIN_SECONDS, WARN_INSPECT_SECONDS` |
| 35 | quality.md | MAJOR | 채택 | `routing_forecast.py forecast, messages.result2.ts reviewAll` |
| 36 | quality.md | MAJOR | 채택 | `anomaly.py score_decision, report_tables.py rows_for_model` |
| 37 | quality.md | MAJOR | 채택 | `domain/resultDecision.ts reviewLoad, screens/result/RoutingForecast.tsx gap` |
| 38 | quality.md | MEDIUM | 채택 | `field_evidence.py summarize, field_tally.py` |
| 39 | inspector.md | MAJOR | 채택 | `line_answers.py PASS_RELEASED, line_inference.py handed_out` |
| 40 | inspector.md | MEDIUM | 채택 | `designation.py pass_criterion, exceptionEnabled` |
| 41 | inspector.md | MEDIUM | 수정 | `designation.py pass_criterion, screens/operation/CriterionEditor.tsx` |
| 42 | inspector.md | MEDIUM | 채택 | `screens/inspection/ReviewMode.tsx Suspicion, ranked` |
| 43 | inspector.md | MEDIUM | 채택 | `inspection_counts.py review_order, inspection.py ranked` |
| 44 | inspector.md | MEDIUM | 채택 | `evaluation_sheets.py eligible, evaluation_records.py trial` |
| 45 | inspector.md | MAJOR | 채택 | `verdicts.py REGION_DEFECT, inspection.py review_region` |
| 46 | inspector.md | MAJOR | 채택 | `live_copies.py settle, inspection.py after_decision` |
| 47 | drift-watch.md | MAJOR | 채택 | `drift_watch.py assess, MIN_WINDOW` |
| 48 | drift-watch.md | MEDIUM | 채택 | `drift.py _watch, collecting` |
| 49 | drift-watch.md | MINOR | 수정 | `screens/operation/DriftWatch.tsx w.chart, drift.py _watch` |
| 50 | drift-watch.md | MEDIUM | 채택 | `drift.py build_drift_reference, _require_manager` |
| 51 | drift-watch.md | MINOR | 수정 | `drift_measures.py range_reference, range_test` |
| 52 | drift-watch.md | MINOR | 채택 | `drift_measures.py range_reference` |
| 53 | drift-watch.md | MEDIUM | 채택 | `designation.py pass_criterion, inspection.py hold_for_drift` |
| 54 | drift-watch.md | MAJOR | 채택 | `pass_stops.py _change_watch, drift_watch.py overlaps` |
| 55 | drift-watch.md | MEDIUM | 채택 | `inspection.py hold_for_drift, line_inference.py drift_held` |
| 56 | drift-watch.md | MAJOR | 채택 | `line_inference.py handed_out, line_answers.py PASS_RELEASED` |
| 57 | drift-watch.md | MEDIUM | 채택 | `line_inference.py take_request, current_answer` |
| 58 | drift-watch.md | MEDIUM | 채택 | `drift_watch.py _apply, drift.py _watch` |
| 59 | where-the-model-looked.md | MEDIUM | 채택 | `components/HeatmapOverlay.tsx reasonCode, screens/result/ReviewView.tsx` |
| 60 | where-the-model-looked.md | MAJOR | 채택 | `explanations.py model_missing, failed` |
| 61 | where-the-model-looked.md | MEDIUM | 채택 | `backend/engine/linear_head_map.py evidence, backend/engine/class_activation.py class_map` |
| 62 | where-the-model-looked.md | MINOR | 채택 | `backend/engine/frozen_features.py resize` |
| 63 | commissioning.md | MEDIUM | 채택 | `commission_io.py service, doctor.py commissioning` |
| 64 | commissioning.md | MINOR | 채택 | `commission.st Unsafe, TestReadback[4]` |
| 65 | commissioning.md | MEDIUM | 채택 | `commission.st Watch, TestRequest[0]` |
| 66 | commissioning.md | MEDIUM | 채택 | `commission.py PASS_WITHHELD, line_inference.py record_line` |
| 67 | commissioning.md | MEDIUM | 채택 | `commission.py verify_camera_clock, CLOCK_CYCLES` |
| 68 | commissioning.md | MEDIUM | 채택 | `commission.py lastDecisionId, commission_report.py detail` |
| 69 | commissioning.md | MINOR | 채택 | `commission.py LateNotice, commission_io.py published` |
| 70 | commissioning.md | MEDIUM | 채택 | `commission.py restore, close_window` |
| 71 | commissioning.md | MEDIUM | 채택 | `commission_report.py finish, samples` |

2번은 분류의 대조 실패를 미측정으로 구별했습니다. 6번은 바로 위의 해시·번호 설명과 합쳤고 11번은 표의 항목명도 바꿨습니다. 22번은 이미 ‘장’에서 ‘건’으로 바뀐 원문에 시간 합산 조건을 더했습니다. 24번은 기간 밖의 미확정 기록도 건수로 적었습니다. 41번은 40번과 겹쳐 한 번만 남겼습니다. 49번은 그림이 보이는 상태를 한정했고 51번은 사진 수에 따른 범위 설명도 손봤습니다.

## 추가 교정

- `895c4d3fb` 이후 서버·화면 이력과 12월 26~27일 병합·교차 점검, 저장값, 모델 파일, 연결 중단 보고서를 대조했습니다.
- 검사 작업자 안내에 연결 복구 후 실패한 판정을 다시 확인하는 순서, 사진 표시 조건과 불합격만 기록할 수 있는 경우를 반영했습니다. `unsaved.ts`, `ReviewMode.tsx`, `LineReview.tsx`를 확인했습니다.
- 품질 담당자 안내와 한계에서 사전 학습을 쓸 수 없는 경우와 직접 지정한 후보의 조건을 구분했습니다. 모델 파일 오류, 도우미의 사진 표시 조건과 이름표 확인 요청 문구도 맞췄습니다. `routes.py`, `scratch_recipe.py`, `search_jobs.py`, `messages.labelRequests.ts`를 확인했습니다.
- 자동 합격의 앞선 확인 대기와 허용 후 확인량 예측 조건은 `field_evidence.py`와 `pass_progress.py`에 맞췄습니다. 라인 연결, 이름표 기준 안내, 배포 안내에도 재전송과 판정 근거 집계, 요청 이름을 반영했습니다. 빠른 시작과 용어집, 보고서, 관리자 안내의 관련 문구도 대조했습니다. 이전 기록의 예외 사유 열은 유지했습니다.

## 제품에서 다시 볼 곳

- `web/src/messages.assistantLocal.ts`의 `regionOnly`, `regionSaved`는 사진 전체 판정이 바뀌지 않는다고 안내합니다. 서버는 영역의 불량 확인을 사진의 불량 의견으로 기록하고 합격 사본을 회수합니다. 해제해도 예전 합격은 되살아나지 않습니다.
- `evaluation_sheets.py`의 `create_evaluation_sheet`는 저장할 때 다시 집계합니다. `require_unchanged`가 대조하는 항목에 사진 목록과 판정 자체가 없어 미리 보기와 저장본의 결론이 다를 수 있습니다.

## 남은 범위와 확인

- 71건 중 판단을 유보한 건은 없습니다. 범위에서 제외한 검사 작업자 안내의 두 사람 확인 문단에 운영 라인 재전송 설명이 남아 있습니다. 이 버전은 `line_answers.py`의 `PASS_RELEASED`가 꺼져 있어 합격을 재검으로 답합니다. 대조표 밖의 편집기 배치와 확신도별 지도 미표시 빈도는 따로 측정하지 않았습니다.
- `manual.test.ts`에서 합격 후보 집계, 단일 범주 예측 두 사례, 기준 완화, 영역 확인, 설정 유지에 관한 이전 기대값 6건을 바꿨습니다. `manualPhrases.test.ts`는 CSV 열의 현재 판 표시까지 서버와 대조합니다.
- 개발 서버 mvr에서 의존성이 없어 첫 타입 검사가 시작되지 않아 웹 잠금 파일로 설치했습니다. 첫 웹 단위 시험은 2,867건 통과, 위 6건 실패, 건너뜀 0건이었습니다. 수정 후 타입 검사와 린트가 통과했고 웹 단위 시험 309개 파일 2,873건이 모두 통과했습니다. 이 중 설명서는 `manual.test.ts` 117건, `manualIndex.test.ts` 4건, `manualPhrases.test.ts` 7건입니다.
- mvr의 첫 브라우저 실행은 임시 캡처 시험을 포함한 미리보기 서버가 시작되지 않아 시험 전에 끝났습니다. 임시 시험의 배열을 고정 길이로 명시한 뒤 빌드와 Chromium 시험 30건이 통과했습니다(실패·건너뜀 0건). `web/e2e/help-report.spec.ts` 28건과 캡처용 2건입니다. 1366×768과 1920×1080에서 검사 작업자 안내의 번호 목록과 저장 실패 안내, 자동 합격의 보류 표와 글머리표, 링크를 원본 크기로 확인했습니다. 두 화면 모두 글자가 겹치거나 가로로 넘치지 않았고 이상 영역 예시 링크로 품질 담당자 안내의 해당 절을 열었습니다.
- mvr에서 공개 실행 제외 목록과 이 트리에 함께 있는 백엔드 시험 14개 파일을 한 프로세스로 돌렸습니다. `backend/tests/`의 `test_review_security_third*.py` 10개와 `test_crosscheck_assistant_door_2026_12_25_names.py`, `test_crosscheck_good_label_seams_2026_12_26.py`, `test_crosscheck_rounds_sixth_2026_12_26.py`, `test_crosscheck_integration_repairs_2026_12_27.py`입니다. 117건 통과, 17건 예상 실패, 1건 실패, 건너뜀 0건입니다.
- 실패한 `backend/tests/test_crosscheck_rounds_sixth_2026_12_26.py::test_queue_uses_the_first_text_reason`만 mvr에서 `-p no:mv_free_apps`로 다시 실행해도 1건 실패했습니다(통과·건너뜀 0건). 두 번 모두 응답은 HTTP 200입니다. 시험은 손상된 라인 기록의 첫 문자열 사유 `pass_candidate_held`를 기대합니다. 현재 `review_queue.py`는 손상을 확인하면 `stored_unreadable`로 덮어씁니다. 통합 때 이 기대값을 검토해야 합니다. 백엔드 코드와 시험은 바꾸지 않았습니다.
- 전체 백엔드 시험과 실제 장비 시험은 실행하지 않았습니다. mvr의 설치, 타입 검사, 린트, Vitest, Playwright와 미리보기 서버, pytest는 종료됐습니다. 이 작업의 남은 프로세스와 미리보기 포트 사용이 없음을 확인하고 `mvr --drop`으로 개발 서버 사본과 임시 폴더를 정리했습니다. 캡처는 저장소에 넣지 않았습니다.
