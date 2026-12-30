# 결정 기록이 쌓인 뒤의 목록과 평가표 (2026-12-29)

## 측정 방법

개발 서버에서 합성 자료를 만들고 같은 자료를 복사해 변경 전후 측정에 썼다. 기준 코드는 `2a03388a1`이다. `backend/tests/bench_scale_2026_12_28.py`의 8번에서 `--filter`로 아래 요청만 골랐다. 각 요청마다 앱을 다시 열고 한 번씩 호출했다. 시간 단위는 초이며 괄호 안은 요청을 시작할 때의 1분 평균 부하다. 일반 목록의 목표는 2초다.

## 결과

| 요청 | 10만 건 이전 | 10만 건 변경 뒤 | 100만 건 이전 | 100만 건 변경 뒤 |
|---|---:|---:|---:|---:|
| 사람이 판정한 검사 사진 20장 | 0.8595 (21.23) | 0.0088 (39.21) | 5.8935 (21.12) | 0.0097 (29.62) |
| 평가표 전체 기간 | 16.2472 (21.04), 200 | 14.2804 (38.63), 200 | 136.0708 (21.11), 409 | 0.1723 (29.62), 409 |
| 평가표 1,000건 | 14.4438 (20.76) | 10.5546 (39.15) | 165.4888 (22.44 → 32.78) | 124.5532 (30.45 → 38.32) |
| 부품 번호 앞부분으로 CSV 200건 | 0.5885 (21.13) | 0.0431 (38.63) | 5.6243 (20.95) | 0.0476 (29.62) |
| 부품 번호 한 개 | 0.0136 (21.13) | 0.0106 (39.21) | 0.0148 (20.95) | 0.0174 (29.62) |
| 현장 설정 | 0.0105 (21.13), 500 | 0.0060 (38.63), 200 | 0.0129 (21.11), 500 | 0.0085 (29.62), 200 |

taskset으로 측정 당시 사용률이 낮았던 코어 6개에 고정했다. 첫 측정은 부하가 24를 넘어 위 표에서 제외했다. 다시 잰 변경 전 100만 건 기간 지정 요청은 도중에 부하가 24를 넘었다. 기존 자료를 복사해 다시 측정할 때는 앱을 다시 연 뒤의 첫 요청을 비교했다. 전체 기간에 해당하는 기록이 10만 건 장부에는 46,428건이어서 평가표를 만들 수 있고, 100만 건 장부에는 464,261건이어서 거절한다. 기간 밖의 놓침도 평가해야 하므로 1,000건을 고르는 경우에도 장부 전체를 확인한다.

변경 뒤의 값은 통합한 코드(`d8b2d6410`)에서 같은 자료를 복사해 쟀다. 100만 건은 조회표를 이미 채운 사본이다. 서버 부하는 변경 전보다 높았다. 목록과 검색, 너무 큰 평가표의 거절은 모두 2초 안이다. 평가표를 만드는 요청은 여전히 전체 기록을 읽어 2초를 넘는다. 100만 건에서는 1,000건짜리 평가표도 2분쯤 걸리므로, 번호가 있는 작업으로 나누어 뒤에서 만드는 방식이 따로 필요하다. 사진 목록과 검색의 조회 범위, 큰 평가표가 전체 판독을 피하는지는 아래 비교 시험에서 확인했다.

## 바뀐 점

- 현장 사진에서 사람이 판정한 검사 사진을 고를 때 마지막 판정 시각과 결정 번호 순으로 찾는다. 판정을 취소했거나 다른 사진에서 판정을 가져온 기록은 색인에 넣지 않는다. JSON으로 읽을 수 없는 행은 건너뛴다. 두 번째 판정자에게 내용을 가려야 하는지는 원래대로 각 행에서 확인한다.
- 업데이트 뒤 처음 서버를 시작하면 프로젝트 확인 중에 기존 결정 장부를 열 때 `decision_records._schema`가 `reviewed_photo_page`를 만든다. 새 장부에서는 빈 표에 만든다. 기존 장부의 첫 연결에 걸린 시간은 100만 건에서 7.6652초(34.58 → 34.40)였다. 새 색인을 포함한 전체 스키마 확인 시간이다. 일반 라인 추론 요청에서 따로 색인을 만들지 않는다.
- 평가표에서 어느 사진을 셀지는 운영 통계가 기록을 정리할 때 함께 적어 둔다. 기록 시각과 접수 시각 중 이른 쪽을 도착 시각으로 쓴다. 최신 기록부터 확인하며 시험 검사와 건너뛴 사진도 기준이나 양품 이름표를 바꾼 흔적이면 그 시각까지의 사진을 제외한다. 같은 시각의 다른 기록과 먼저 접수한 사진까지 고려해 100,001건 이상임이 확실해지면 409로 답한다. 이때 오류의 `details.records`는 확인한 최소 건수다. 기간을 지정하지 않으면 서버 시계보다 앞선 기록도 포함한다.
- 업데이트 전의 기록은 기존 통계 색인 작업이 나누어 정리한다. 정리가 끝나지 않았거나, 색인과 장부가 다르거나, 읽는 중에 장부가 바뀌면 전체 기록으로 다시 판단한다. 이 경우에는 2초 안에 거절한다는 보장이 없다. 기존 100만 건을 2,000건씩 읽어 새 조회표를 준비하는 데 411.96초(34.40 → 48.56)가 걸렸다. 측정에서는 다음 묶음까지 쉬는 시간을 빼고 정리 함수를 연달아 호출했다. 실제 서버에서는 쓰기 요청을 위해 묶음 사이에 쉰다.
- 영문·숫자 부품 번호 앞부분이 일치하는 기록이 많으면 시간 색인에서 최근 2,048건까지 확인한다. 사람의 판정 보류 여부를 확인하는 조건이면 512건까지다. 다음 페이지가 있는지 확인하는 한 건까지 모으지 못하면 부품 번호 색인으로 같은 요청을 다시 처리한다. 결과가 적은 번호는 처음부터 부품 번호 색인을 쓴다.
- 현장 설정의 500은 측정 자료를 만들 때 표본 추출을 막으려고 기본 비율을 0으로 둔 탓이다. 실제 기본값은 5%이며 설정 입력은 1~100%만 받는다. 측정용 사진을 만든 뒤 원래 비율을 되돌린다. 제품의 설정 검사는 그대로 두었다.

## 남은 일

평가표를 만들 수 있는 경우에는 기간 밖의 놓침 한 건도 결론을 바꿀 수 있다. 따라서 지금도 전체 기록을 읽는다. 1,000건을 고르는 측정에서는 이틀 전 하루를 지정하고 그날 끝에서 1,001번째 기록 시각에 기준을 정했다. `--filter 'evaluation-sheet-preview?firstDay'`로 이 경우만 고를 수 있다.

작업 번호로 결과를 받는 변경은 요청한 약 120줄 범위를 넘으므로 이번에는 넣지 않았다. `evaluation_jobs.run`에 미리 보기와 저장을 구분해 등록하고 두 요청의 202 응답을 정의해야 한다. 지금 조회 화면은 작업이 끝나면 처음 조회를 반복한다. 평가표는 그 사이에 라인 기록이 늘면 다시 세기 시작하므로 끝난 작업의 결과를 직접 열어야 한다. 화면을 나갔다 돌아와도 프로젝트별로 선택한 기간과 작업 번호를 복구하고, 같은 저장 요청이 중복되지 않도록 해야 한다. 저장 전에 기준과 권한이 여전히 유효한지도 확인해야 한다.

## 확인

개발 서버(mvr)의 임시 사본에서 수정 네 곳을 각각 무력화한 뒤 새 시험 네 개가 모두 실패하는 것을 확인했다. 같은 파일의 나머지 7건은 이 실행에서 제외했다. 시험 뒤 사본은 원래 코드로 돌렸다.

- `backend/tests/test_scale_requests_2026_12_29.py::test_reviewed_photo_pages_match_full_sort`에서 사진 조건을 빼면 장부 전체를 읽고 임시 표에서 정렬했다.
- `backend/tests/test_scale_requests_2026_12_29.py::test_sheet_limit_matches_fixed_at_and_full_read`에서 미리 세기를 건너뛰면 전체 판독에 들어갔다.
- `backend/tests/test_scale_requests_2026_12_29.py::test_part_pages_match_prefix_index_and_border`에서 시간순 조회를 빼면 부품 번호 비교가 3,211회로 늘었다. 시험의 상한은 400회 미만이다.
- `backend/tests/test_scale_requests_2026_12_29.py::test_sweep_reads_real_audit_default`에서 기본값을 되돌리지 않으면 0%가 설정 검사에서 거절됐다.

측정과 시험은 개발 서버에서 모두 종료됐다. 실행 목록에서 남은 측정·시험 프로세스가 없는지 확인했다. 공개 실행 결과를 기다리던 로컬 프로세스만 종료했고 이미 제출한 공개 시험은 계속 진행 중이다. 개발 서버의 합성 자료를 다시 측정하려고 작업 사본 삭제는 보류했다. 100만 건은 조회표를 채운 복사본도 남겼다. 종료 전 확인한 부하는 39.93으로 측정 조건(24 미만)에 맞지 않았다.

- 개발 서버(mvr)에서 `backend/tests/test_scale_requests_2026_12_29.py` 11건을 통과했다. 이전 버전 장부와 함께 사진 4,100건, 평가 기록 5,000건, 검색 기록 3,200건을 각각 넣었다. 같은 시각의 기록과 페이지 끝의 한 건까지 대조했다. 조회 계획에서 사진은 `reviewed_photo_page`, 넓은 번호 검색은 `trend_facts_at`, 적은 번호 검색은 `trend_facts_part`를 썼다. 검사 사진 본문을 확인한 횟수와 부품 번호 비교 횟수, 평가표에서 살펴본 기록 수를 검사했다.
- mvg 52380233192에서 `test_scale_requests_2026_12_29.py`, `test_evaluation_sheets.py`, `test_crosscheck_evalsheet_2026_12_22.py`를 실행해 113건 통과, 1건 실패, 건너뜀 0건이었다. `backend/tests/test_scale_requests_2026_12_29.py::test_reviewed_photo_pages_match_full_sort`에서 새 색인을 만들기 전에 기존의 다른 색인이 깨진 JSON 입력을 거절했다. 새 색인의 실제 생성문을 별도 표에서 검사하도록 시험을 고친 뒤 위 개발 서버 실행에서 통과했다.
- mvg 52381408271에서 `web/e2e-http`의 `evaluation-sheet.spec.ts`, `operation-samples.spec.ts`, `setting-criteria.spec.ts`, `trends.spec.ts` 24건을 통과했다. 실패와 건너뜀은 없었다.
- mvg 52382641880에서 웹 타입 검사, 린트, 단위 시험, 빌드가 모두 통과했다. 실행 결과에 단위 시험 건수는 따로 나오지 않았다. 개발 서버에서 `generate_api_types.py`, `generate_web_api_types.py`, `generate_assistant_coverage.py`를 각각 `--check`로 확인했고 차이가 없었다.
- 백엔드 전체 시험은 통합 단계에서 한 번 실행하므로 이 작업에서는 실행하지 않았다.
- mvg 52383376697의 `web/e2e-team`에서 `line-resume.spec.ts`, `line-review.spec.ts`, `roles.spec.ts`, `second-check.spec.ts`, `stage-settle.spec.ts` 18건을 통과했다. 실패와 건너뜀은 없었다.
- 모듈과 경로 이름으로 찾은 백엔드 241개 파일과 연동 3개 파일을 mvg pytest로 제출했다. 제출한 코드 커밋은 `2c64e997b`이며 공개 시험용 사본은 `e171c951b`다. 결과는 아직 나오지 않았다. 아래 목록은 제출 범위다. 공개 실행 대상에서 제외된 22개 파일과 일반 결정 목록을 부르는 HTTP 시험 4개(`line.spec.ts`, `review-photo.spec.ts`, `sf-admin.spec.ts`, `stage-pages.spec.ts`)는 이번 회차에 확인하지 못했다.

<details>
<summary>mvg pytest 제출 파일</summary>

```text
backend/tests/test_a_page_shows_one_moment_2026_12_25.py
backend/tests/test_acceptance_clock.py
backend/tests/test_acceptance_disk_faults.py
backend/tests/test_acceptance_gpu_loss.py
backend/tests/test_acceptance_kill_operation.py
backend/tests/test_acceptance_line_burst.py
backend/tests/test_acceptance_load.py
backend/tests/test_acceptance_object_ids.py
backend/tests/test_acceptance_outbound.py
backend/tests/test_alert_mail.py
backend/tests/test_answer_of_the_model_2026_12_25.py
backend/tests/test_api_v2_lifecycle.py
backend/tests/test_assistant_decision_preview.py
backend/tests/test_assistant_product_journeys.py
backend/tests/test_assistant_project_removal.py
backend/tests/test_assistant_settings_preview.py
backend/tests/test_assistant_trends.py
backend/tests/test_backup_while_writing_2026_12_24.py
backend/tests/test_camera_preview_upgrade.py
backend/tests/test_carried_decisions.py
backend/tests/test_check_and_publication_2026_12_23.py
backend/tests/test_copy_folder_mark_2026_12_24.py
backend/tests/test_copy_folders_follow_2026_12_23.py
backend/tests/test_copy_moves_2026_12_24.py
backend/tests/test_copy_receipts_2026_12_22.py
backend/tests/test_copy_retention_2026_12_22.py
backend/tests/test_count_of_both_sides_2026_12_25.py
backend/tests/test_crosscheck_admin_copy_folders_2026_12_23.py
backend/tests/test_crosscheck_allowed_folders_round2_2026_12_22.py
backend/tests/test_crosscheck_allowed_folders_round3_2026_12_22.py
backend/tests/test_crosscheck_astra_fix_2026_12_20.py
backend/tests/test_crosscheck_deploy_2026_12_22.py
backend/tests/test_crosscheck_drift_2026_12_20.py
backend/tests/test_crosscheck_evalsheet_2026_12_22.py
backend/tests/test_crosscheck_existing_evalsheet_2026_12_22.py
backend/tests/test_crosscheck_existing_linehard_2026_12_22.py
backend/tests/test_crosscheck_existing_verdictout_2026_12_22.py
backend/tests/test_crosscheck_fixes.py
backend/tests/test_crosscheck_followup_2026_12_19.py
backend/tests/test_crosscheck_guard_2026_12_22.py
backend/tests/test_crosscheck_held_2026_12_28.py
backend/tests/test_crosscheck_join_2026_12_23.py
backend/tests/test_crosscheck_join_3c_2026_12_24.py
backend/tests/test_crosscheck_join_recheck_2026_12_23.py
backend/tests/test_crosscheck_join_recheck_2_2026_12_23.py
backend/tests/test_crosscheck_join_recheck_3_2026_12_23.py
backend/tests/test_crosscheck_join_recheck_4_2026_12_24.py
backend/tests/test_crosscheck_join_recheck_5_2026_12_24.py
backend/tests/test_crosscheck_join_recheck_6_2026_12_24.py
backend/tests/test_crosscheck_line_round_2026_12_23.py
backend/tests/test_crosscheck_line_server_2026_12_22.py
backend/tests/test_crosscheck_linehard_2026_12_22.py
backend/tests/test_crosscheck_lineorig_2026_12_22.py
backend/tests/test_crosscheck_lineorig_round2_2026_12_22.py
backend/tests/test_crosscheck_mutation_2026_12_17.py
backend/tests/test_crosscheck_paths.py
backend/tests/test_crosscheck_perf_2026_12_20.py
backend/tests/test_crosscheck_perf_round3_2026_12_22.py
backend/tests/test_crosscheck_perf_round4_2026_12_23.py
backend/tests/test_crosscheck_perf_round5_2026_12_23.py
backend/tests/test_crosscheck_regionalign_round2_2026_12_22.py
backend/tests/test_crosscheck_resultcounts_2026_12_22.py
backend/tests/test_crosscheck_review_guard_2026_12_20.py
backend/tests/test_crosscheck_verdict_round5_2026_12_22.py
backend/tests/test_crosscheck_verdict_round6_2026_12_22.py
backend/tests/test_crosscheck_verdict_second_2026_12_19.py
backend/tests/test_damaged_history_loses_no_reject_2026_12_26.py
backend/tests/test_day_one_calibration.py
backend/tests/test_day_one_routing.py
backend/tests/test_decision_store_creation.py
backend/tests/test_decision_summary.py
backend/tests/test_deleted_reject_2026_12_23.py
backend/tests/test_doubted_values_2026_12_26.py
backend/tests/test_drift_hold_paths.py
backend/tests/test_drift_watch.py
backend/tests/test_earlier_forms_2026_12_24.py
backend/tests/test_earlier_records_2026_12_24.py
backend/tests/test_edge_candidate_2026_12_27.py
backend/tests/test_ended_copies_leave_first_2026_12_25.py
backend/tests/test_evaluation_class_roles.py
backend/tests/test_evaluation_identity_2026_12_29.py
backend/tests/test_evaluation_integrity.py
backend/tests/test_evaluation_orientation_2026_12_22.py
backend/tests/test_evaluation_sheet_basis.py
backend/tests/test_evaluation_sheets.py
backend/tests/test_every_shared_reason_ends_in_a_round_2026_12_25.py
backend/tests/test_evidence_outlook.py
backend/tests/test_explanation_access_2026_12_22.py
backend/tests/test_field_evidence.py
backend/tests/test_field_learning_stops.py
backend/tests/test_field_photos_mark_a_whole_search_2026_12_25.py
backend/tests/test_field_tally_2026_12_24.py
backend/tests/test_files_leave_as_one_moment_2026_12_25.py
backend/tests/test_first_opinion_join_2026_12_24.py
backend/tests/test_first_opinion_reader_2026_12_23.py
backend/tests/test_first_opinion_unseen_2026_12_22.py
backend/tests/test_getitune_journey.py
backend/tests/test_held_files_2026_12_27.py
backend/tests/test_history_belongs_together_2026_12_26.py
backend/tests/test_history_entries_2026_12_24.py
backend/tests/test_history_entries_line_2026_12_24.py
backend/tests/test_hold_reasons_across_paths.py
backend/tests/test_index_fill_2026_12_27.py
backend/tests/test_inspection_carry.py
backend/tests/test_inspection_ledger_contention.py
backend/tests/test_inspection_runs.py
backend/tests/test_inspection_shutdown_2026_12_26.py
backend/tests/test_inspection_waits_for_its_file_2026_12_25.py
backend/tests/test_interrupted_copies_2026_12_23.py
backend/tests/test_join_admin_2026_12_26.py
backend/tests/test_join_copy_folders_2026_12_23.py
backend/tests/test_join_repaired_copies_2026_12_24.py
backend/tests/test_kept_line_photos.py
backend/tests/test_label_names_2026_12_25.py
backend/tests/test_label_requests.py
backend/tests/test_last_question_before_a_copy_2026_12_25.py
backend/tests/test_ledger_follows_2026_12_23.py
backend/tests/test_ledger_without_records_2026_12_25.py
backend/tests/test_legacy_decision_projection.py
backend/tests/test_line_answers_2026_12_22.py
backend/tests/test_line_capture_2026_12_22.py
backend/tests/test_line_capture_evidence.py
backend/tests/test_line_commissioning.py
backend/tests/test_line_confirmation_join_2026_12_24.py
backend/tests/test_line_dispute_2026_12_24.py
backend/tests/test_line_first_reject_2026_12_22.py
backend/tests/test_line_inference.py
backend/tests/test_line_join_2026_12_23.py
backend/tests/test_line_originals.py
backend/tests/test_line_originals_ledger.py
backend/tests/test_line_pass_not_released_2026_12_22.py
backend/tests/test_line_pass_stop_2026_12_22.py
backend/tests/test_line_photo_parts.py
backend/tests/test_line_prerequisites_2026_12_22.py
backend/tests/test_line_resend_c5_c10_2026_12_22.py
backend/tests/test_line_timing.py
backend/tests/test_line_unjudgeable_photo_2026_12_22.py
backend/tests/test_lost_ledger_2026_12_27.py
backend/tests/test_manual_earlier_copies_2026_12_25.py
backend/tests/test_model_binding_2026_12_22.py
backend/tests/test_model_files_and_the_pass_folder_2026_12_25.py
backend/tests/test_model_without_the_good_class_2026_12_26.py
backend/tests/test_no_project_waits_for_another_2026_12_25.py
backend/tests/test_notice_fields_2026_12_23.py
backend/tests/test_notice_follow_2026_12_23.py
backend/tests/test_older_file_loses_no_reject_2026_12_25.py
backend/tests/test_older_inspection_file_2026_12_25.py
backend/tests/test_one_project_stops_no_start_2026_12_23.py
backend/tests/test_one_verdict_at_every_exit.py
backend/tests/test_only_the_learned_good_class_passes_2026_12_26.py
backend/tests/test_open_totals_2026_12_23.py
backend/tests/test_operating_model.py
backend/tests/test_operations_stage2.py
backend/tests/test_opinions_2026_12_22.py
backend/tests/test_papers_first_page_2026_12_24.py
backend/tests/test_pass_copy_place_2026_12_22.py
backend/tests/test_pass_copy_publications_2026_12_22.py
backend/tests/test_pass_progress.py
backend/tests/test_per_verdict_copy_files_2026_12_23.py
backend/tests/test_photo_catalogue_creation.py
backend/tests/test_photo_hold_gap_2026_12_22.py
backend/tests/test_polish_safety.py
backend/tests/test_project_decision_access.py
backend/tests/test_project_roles.py
backend/tests/test_queue_in_parts_2026_12_25.py
backend/tests/test_quiet_ledger_2026_12_23.py
backend/tests/test_raw_records_tell_no_waiting_pass_2026_12_25.py
backend/tests/test_reason_of_the_photo.py
backend/tests/test_record_recovery_2026_12_23.py
backend/tests/test_records_keep_what_judged_2026_12_25.py
backend/tests/test_region_hidden.py
backend/tests/test_registered_folder_intake.py
backend/tests/test_reject_taken_back_stays_so_2026_12_26.py
backend/tests/test_rejected_picture_elsewhere_2026_12_25.py
backend/tests/test_released_folder_copies_2026_12_22.py
backend/tests/test_replaced_copy_2026_12_25.py
backend/tests/test_restore_ends_carried_passes_2026_12_23.py
backend/tests/test_restore_followup.py
backend/tests/test_restored_passes_2026_12_24.py
backend/tests/test_review_astra_walk_2026_12_19.py
backend/tests/test_review_claude_allowed_folders_2026_12_22.py
backend/tests/test_review_claude_explain_2026_12_22.py
backend/tests/test_review_claude_guard_2026_12_22.py
backend/tests/test_review_claude_perf_2026_12_22.py
backend/tests/test_review_counts.py
backend/tests/test_review_firstuser_2026_12_19.py
backend/tests/test_review_gemini_recheck_guidance_2026_12_22.py
backend/tests/test_review_guard_carry_2026_12_22.py
backend/tests/test_review_pace_2026_12_20.py
backend/tests/test_review_realdata_fixes_2026_12_18.py
backend/tests/test_review_upgrade.py
backend/tests/test_review_verdict_fixes_2026_12_18.py
backend/tests/test_review_verdict_fourth_2026_12_19.py
backend/tests/test_review_verdict_fourth_fixes_2026_12_20.py
backend/tests/test_review_verdict_third_2026_12_19.py
backend/tests/test_rollback_set_aside_2026_12_22.py
backend/tests/test_round6_cut_2026_12_23.py
backend/tests/test_scale_requests_2026_12_29.py
backend/tests/test_second_opinion_in_review_2026_12_23.py
backend/tests/test_second_person_and_older_file_2026_12_26.py
backend/tests/test_second_reject_holds_2026_12_25.py
backend/tests/test_secondcheck_undo_2026_12_24.py
backend/tests/test_seen_values_2026_12_24.py
backend/tests/test_server_certificate.py
backend/tests/test_server_setup.py
backend/tests/test_settled_agreement_2026_12_23.py
backend/tests/test_shown_photo_2026_12_22.py
backend/tests/test_single_photo_door_2026_12_25.py
backend/tests/test_site_time_2026_12_24.py
backend/tests/test_start_count_2026_12_29.py
backend/tests/test_stop_numbers_2026_12_23.py
backend/tests/test_storage_waits_2026_12_24.py
backend/tests/test_stored_values_2026_12_26.py
backend/tests/test_team_relocation.py
backend/tests/test_team_restore_decisions.py
backend/tests/test_unclear_answers_hold_2026_12_25.py
backend/tests/test_undo_recorded_as_disagreement.py
backend/tests/test_unmatched_records_2026_12_23.py
backend/tests/test_unmatched_withheld_2026_12_25.py
backend/tests/test_unproven_side_values_2026_12_22.py
backend/tests/test_unread_notices_2026_12_23.py
backend/tests/test_unreadable_action_2026_12_25.py
backend/tests/test_unreadable_evidence_2026_12_23.py
backend/tests/test_unreadable_files_2026_12_24.py
backend/tests/test_unsupported_good_2026_12_24.py
backend/tests/test_upgrade_opinions_corpus.py
backend/tests/test_v2_drift.py
backend/tests/test_v2_evaluation_charts.py
backend/tests/test_v2_field_learning.py
backend/tests/test_v2_operation_trends.py
backend/tests/test_v2_photo_organize.py
backend/tests/test_verdict_enumeration.py
backend/tests/test_verdict_legacy_upgrade.py
backend/tests/test_verdict_merge_2026_12_22.py
backend/tests/test_waiting_inspection_says_so_2026_12_25.py
backend/tests/test_waiting_pass_outputs_2026_12_22.py
backend/tests/test_watch_intake.py
backend/tests/test_watch_replaced_photos.py
backend/tests/test_watch_rule_2026_12_23.py
backend/tests/test_weak_model_no_pass_2026_12_25.py
backend/tests/test_withdrawn_history.py
integrations/tests/test_doctor.py
integrations/tests/test_replay.py
integrations/tests/test_soak.py
```

</details>
