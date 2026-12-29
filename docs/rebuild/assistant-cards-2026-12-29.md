# 도우미 승인 카드와 판정 이력

사람이 승인하기 전에는 프로젝트를 바꾸지 않습니다. 카드에 더한 이름과 사진, 모델 판단은 도우미 공급자에게 보내지 않습니다. 합격 판정과 운영 모델 직접 지정은 종전대로 해당 화면에서만 할 수 있습니다.

| 항목 | 전에는 | 지금은 | 확인한 사례 |
|---|---|---|---|
| 1 · S374 a | 모델 번호 | 이름, 학습 시작 시각, 구별되는 번호, 현재·과거 운영 여부 | 이름과 번호 앞 여섯 자가 같은 모델 두 개 |
| 2 · S374 e·f | 박스 수와 좌표 | 저장하거나 확인할 박스를 사진에 그리고 번호별 이름표와 삭제 수를 표시 | 회전 박스, 전부 지우기, 101개, 사진 밖 좌표, 승인 전 다른 사람이 수정 |
| 3 · S374 b·c·d | 사진이나 판정 번호 | 제외·학습 후보·평가 고정 사진의 이름과 현재 이름표, 전체 장수, 이전·다음 쪽 | 5천 장 중 첫 8장만 요청, 다른 계정의 사진 접근 거부 |
| 4 · S212 c | 바뀔 판정 | 검사 사진과 확대 화면에 모델 판단과 점수도 표시 | 일반 분류, 판단을 가린 표본, 근거를 쓸 수 없는 옛 결과 |
| 5 · S410 | 설정 변경에도 같은 경고 | 복구할 수 없는 파일이나 중단되는 작업을 명시 | 쓰기 도구 목록과 대조, 이름 변경과 모델 삭제 비교 |
| 6 · S408 | 판정 대상을 확인할 수 없다는 안내 | 삭제 기록이 있으면 이미 삭제한 검사라고 안내 | 판정·보관·보고서 승인 대기 중 검사 삭제 |
| 7 · S411 a·b | 실패 상태만 표시, 삭제 거절 사유 불명 | 기록된 중지 사유와 삭제 전 보관 절차를 안내 | 입력 폴더를 열지 못한 검사, 보관 전 삭제 |
| 8 · S212 b·R149 b·c | 판정자 이름에만 도우미 승인 표시 | 첫 문자 리더 자동 지정과 자동 합격 예외 해제에도 표시, 이름표 수정 기록에 저장, 결정 기록에서 쪽별 집계 | 개별·일괄 수정, 도우미 승인과 표시 없는 판정, 취소·비공개 항목 제외 |
| 9 · S403 | 승인 직후 같은 자리를 누르면 지난 요청이 열림 | 포인터를 옮길 때까지 펼치기와 목록 단추를 보호하고 키보드는 바로 받음 | 승인 자리에 지난 요청과 펼치기 단추를 차례로 놓고 클릭 후 Enter |
| 10 · S404 | 로그인이 끝난 카드도 승인됐다고 표시 | 실행하지 않은 이유를 표시하고, 응답이 없으면 서버 확인 전까지 다시 누를 수 없음 | 같은 사람 재로그인, 다른 창에서 승인, 응답과 조회 차단 후 복구 |

모델을 비교하거나 전처리·사전 박스·검사에 쓴 모델도 같은 방식으로 구별합니다. 사진 되돌리기, 정보 수정, 담당자 지정에도 사진 목록을 넣었습니다. 중지 사유는 실패한 실시간 검사를 끝낼 때도 보입니다. 기존 카드에도 실행할 값이 있었고 서버에 재시작 사유가 남아 있었습니다. 마스크 저장과 기준값 맞춤에는 승인 카드가 없어 해당 화면에서만 처리합니다. 이름표 수정 내역을 따로 보여 주는 화면은 추가하지 않았습니다.

## 확인 결과

개발 서버에서 API 타입 두 벌과 도우미 기능 목록을 다시 생성했습니다. 팀 서버와 모의 공급자로 1366×768과 1920×1080에서 모델 삭제, 박스 저장·확인·빈 결과·사진 오류, 사진 제외와 다음 쪽·복원·정보·담당자·삭제, 학습 후보·평가 고정, 판정과 설정, 실시간 검사 재시작, 보관 전 삭제와 삭제된 검사, 지정 이력과 결정 기록, 지난 요청과 로그인 만료·응답 유실을 확인했습니다. 긴 카드는 끝까지 읽었습니다. 5천 장 사례에서는 첫 쪽의 사진 8장만 그리는지 확인했고 여는 시간은 재지 않았습니다. 사전 박스 확인과 재시작, 지정 표시에는 예시 응답을 넣었습니다. 사진은 저장소 밖에 두었습니다.

수치는 통과 / 실패 / 건너뜀 / 예상 실패 순입니다. 중복 사례가 있어 합산하지 않았습니다.

- mvr 웹 타입 검사·ESLint·Prettier 통과, 단위 354개 파일 3232 / 0 / 0 / 1. 화면 확인 세 차례는 각각 1건, 3건, 3건 모두 통과했습니다.
- mvg assistant 전체 52502657704 48 / 0 / 0 / 0, 두 사례 추가 후 52515871717 49 / 1 / 0 / 0, 최종 52530739927 50 / 0 / 0 / 0. mvg browser 52515098308 22 / 0 / 24 / 0, 52519490345 59 / 0 / 24 / 0. mvg http 52517763440 20 / 0 / 0 / 0.
- 백엔드 선별 검사에서 mvr 56개 파일 1083 / 8 / 11 / 21, mvg pytest 52485540401 90개 파일 3203 / 14 / 22 / 75, 단일 프로세스 52505849414 16개 파일 425 / 7 / 17 / 0. 경고 위치와 도구 목록, 기존 메모 대조 목록, 두 계정 시험의 종료 처리를 고쳤습니다.
- 최종 코드 `5eb3b55d3a`의 백엔드 선별 검사는 mvg pytest 52520437199에서 118개 파일 3990 / 5 / 42 / 77, 공개 검사에서 제외한 28개 파일은 mvr에서 305 / 1 / 0 / 19입니다. 전체 백엔드 검사는 하지 않았습니다. 통합 때 실행합니다. 개발 서버에서 실행한 검사와 팀 서버가 모두 끝났습니다. 남은 프로세스와 열린 시험 포트가 없음을 확인하고 `mvr --drop`으로 정리했습니다.

## 남은 문제

mvr에서 정리 플러그인을 끄고 13건을 다시 실행해 7건이 통과했습니다. 나머지 6건은 시작점 `55f5f7dacf`에서도 같은 이유로 실패했습니다. 두 사람 확인의 첫 판정, 라인 대기열의 SQL 함수, 약한 모델의 검사 업로드 2건, 모델 재지정 2건입니다. 도우미 창의 키보드 초점 검사는 두 번째 실행에서 한 번 실패하고 마지막 실행에서 통과했습니다.

## 설명서에 넣을 문장

승인하기 전에 모델 이름과 번호, 사진과 이름표를 확인하십시오. 사진이 많으면 ‘다음 항목’으로 나머지를 볼 수 있습니다. 박스 번호를 누르면 해당 윤곽이 강조됩니다. 사진이나 박스를 모두 표시할 수 없으면 사진과 이름표 화면에서 확인하십시오. ‘도우미 승인’은 사람이 카드에서 승인했다는 뜻입니다. 표시가 없는 옛 기록은 승인 경로를 알 수 없습니다. 로그인이 끝난 카드의 작업은 새로 요청하십시오. 승인 응답이 오지 않으면 도우미가 서버에서 상태를 확인할 때까지 기다리십시오.

<details>
<summary>실행 중 한 번이라도 실패한 사례와 검사 파일</summary>

mvr 첫 실행

```text
backend/tests/test_assistant_project_removal.py::test_project_removal_shows_archived_runs_and_delivery_counts_before_approval
backend/tests/test_assistant_job_preview.py::test_stop_approval_matches_the_reserved_import[stopped-while-waiting]
backend/tests/test_assistant_job_preview.py::test_stop_approval_matches_the_reserved_import[active]
backend/tests/test_assistant_card_details.py::test_every_writing_tool_says_whether_there_is_a_loss
backend/tests/test_assistant_reads_change_nothing_2026_12_22.py::test_no_preview_read_or_refused_card_changes_a_file[clean-admin]
```

mvr 첫 실행 · 52505849414

```text
backend/tests/test_assistant_photo_edits.py::test_bound_exclusion_thumbnails_keep_the_project_access_check
backend/tests/test_assistant_approval_door_2026_12_24.py::test_every_reason_of_an_approval_tool_is_answered
```

mvr 첫 실행 · mvr 재검사 · mvr 시작점 · mvr 최종

```text
backend/tests/test_crosscheck_rounds_sixth_2026_12_26.py::test_line_queue_keeps_a_single_reason
```

52485540401

```text
backend/tests/test_review_security_fixes_2026_12_17.py::test_snapshot_deletion_names_the_frozen_record_and_rechecks_it[decline]
backend/tests/test_review_security_fixes_2026_12_17.py::test_snapshot_deletion_names_the_frozen_record_and_rechecks_it[replace]
backend/tests/test_review_security_fixes_2026_12_17.py::test_snapshot_deletion_names_the_frozen_record_and_rechecks_it[approve]
backend/tests/test_line_key_review.py::test_assistant_keeps_the_original_approval_through_the_line_key_transaction[waiting-rename]
backend/tests/test_line_key_review.py::test_assistant_keeps_the_original_approval_through_the_line_key_transaction[waiting-monitor]
backend/tests/test_line_key_review.py::test_assistant_keeps_the_original_approval_through_the_line_key_transaction[waiting-revoke]
backend/tests/test_line_key_review.py::test_assistant_keeps_the_original_approval_through_the_line_key_transaction[dispatch-rename]
backend/tests/test_line_key_review.py::test_assistant_keeps_the_original_approval_through_the_line_key_transaction[dispatch-monitor]
backend/tests/test_line_key_review.py::test_assistant_keeps_the_original_approval_through_the_line_key_transaction[dispatch-revoke]
```

52485540401 · 52505849414 · mvr 재검사 · mvr 시작점 · 52520437199

```text
backend/tests/test_crosscheck_paths.py::test_disagreement_with_a_pass_of_a_model_reject_does_not_restore_the_automatic_reject
backend/tests/test_no_read_adds_a_file_to_a_designated_model_2026_12_25.py::test_the_pages_say_it_and_a_manager_designates_the_model_again[anomaly]
backend/tests/test_no_read_adds_a_file_to_a_designated_model_2026_12_25.py::test_the_pages_say_it_and_a_manager_designates_the_model_again[segmentation]
backend/tests/test_weak_model_no_pass_2026_12_25.py::test_a_model_too_weak_for_the_raised_threshold_passes_nothing_by_itself[detection]
backend/tests/test_weak_model_no_pass_2026_12_25.py::test_a_model_too_weak_for_the_raised_threshold_passes_nothing_by_itself[segmentation]
```

52515871717

```text
keys.spec.ts :: 도우미에서 누른 키는 뒤의 화면에서 판정을 기록하거나 되돌리거나 닫지 않는다
```

최종 선별 파일에서 공통 경로 `backend/tests/test_`와 확장자 `.py`는 생략합니다.

mvr — `crosscheck_assistant_door_2026_12_25`, `crosscheck_assistant_door_2026_12_25_names`, `crosscheck_assistant_merge_2026_12_29`, `crosscheck_deletion_2026_12_24`, `crosscheck_deletion_recheck_2026_12_24`, `crosscheck_deletion_recheck_2_2026_12_24`, `crosscheck_explain_merge_2026_12_28`, `crosscheck_good_label_seams_2026_12_26`, `crosscheck_integration_repairs_2026_12_27`, `crosscheck_rounds_sixth_2026_12_26`, `crosscheck_seams_2026_12_29`, `crosscheck_web_models_2026_12_29`, `crosscheck_web_operation_2026_12_29`, `crosscheck_writes_data_2026_12_29`, `crosscheck_writes_operation_2026_12_29`, `review_security_third_2026_12_22`, `review_security_third_c_au_manual_a_mounted_2026_12_23`, `review_security_third_c_fx_deploy_1_2026_12_23`, `review_security_third_c_fx_evalinput_1_2026_12_23`, `review_security_third_c_fx_verdictout_1_2026_12_23`, `review_security_third_ft_adminops_1_2026_12_22`, `review_security_third_ft_upgradecmp_1_2026_12_22`, `review_security_third_fx_linehard_1_2026_12_22`, `review_security_third_fx_verdictout_1_2026_12_22`, `review_security_third_rc_explain_1_2026_12_22`, `review_security_third_rc_guard_1_2026_12_22`, `review_security_third_rc_line_1_2026_12_22`, `review_security_third_rc_perf_1_2026_12_22`

mvg pytest — `a_good_role_without_its_label_ends_2026_12_26`, `a_name_that_looks_like_the_good_label_2026_12_26`, `admin_folder_labels`, `after_live_walk_2026_12_25`, `allowed_folders`, `api_v2_prelabel`, `api_v2_report_cover`, `assistant_after_the_join_2026_12_29`, `assistant_approval_delivery`, `assistant_approval_door_2026_12_24`, `assistant_card_details`, `assistant_cards_match_writes_2026_12_22`, `assistant_decision_preview`, `assistant_destination`, `assistant_good_label_2026_12_24`, `assistant_job_preview`, `assistant_operation_preview`, `assistant_photo_edits`, `assistant_prelabel_preview`, `assistant_product_journeys`, `assistant_project_removal`, `assistant_reads_change_nothing_2026_12_22`, `assistant_route_metadata`, `assistant_second_check_2026_12_22`, `assistant_settings_preview`, `assistant_subscription`, `assistant_tool_disclosure`, `assistant_write_values`, `backup_while_writing_2026_12_24`, `card_ends_no_model_hold_2026_12_29`, `crosscheck_allowed_folders_2026_12_20`, `crosscheck_allowed_folders_round2_2026_12_22`, `crosscheck_astra_fix_2026_12_20`, `crosscheck_astra_round2_2026_12_22`, `crosscheck_astra_round3_2026_12_22`, `crosscheck_drift_2026_12_20`, `crosscheck_explain_2026_12_20`, `crosscheck_fixes`, `crosscheck_join_3c_2026_12_24`, `crosscheck_linehard_2026_12_22`, `crosscheck_linetime_2026_12_22`, `crosscheck_mutation_2026_12_17`, `crosscheck_paths`, `crosscheck_perf_2026_12_20`, `crosscheck_perf_round2_2026_12_22`, `crosscheck_perf_round3_2026_12_22`, `crosscheck_perf_round4_2026_12_23`, `crosscheck_regionalign_round2_2026_12_22`, `crosscheck_resultcounts_2026_12_22`, `crosscheck_review_guard_2026_12_20`, `crosscheck_upgrade_merge_2026_12_28`, `crosscheck_verdict`, `crosscheck_verdict_round5_2026_12_22`, `crosscheck_verdict_second_2026_12_19`, `day_one_calibration`, `day_one_routing`, `designation_reasons_2026_12_25`, `earlier_forms_2026_12_24`, `earlier_good_name_by_a_photo_2026_12_26`, `ended_name_of_the_good_label_2026_12_26`, `evaluation_files_2026_12_25`, `evaluation_identity_2026_12_29`, `evaluation_orientation_2026_12_22`, `evaluation_sheets`, `every_shared_reason_ends_in_a_round_2026_12_25`, `field_evidence`, `found_miss_needs_two_2026_12_29`, `getitune_cuda`, `getitune_journey`, `good_label_readers_2026_12_24`, `good_label_waiting_2026_12_24`, `inspection_region`, `iteration_switches`, `label_names_2026_12_25`, `label_requests`, `label_twins_2026_12_25`, `line_inference`, `line_key_review`, `line_pass_not_released_2026_12_22`, `line_resend_c5_c10_2026_12_22`, `line_timing`, `may_inspect_2026_12_25`, `model_binding_2026_12_22`, `model_bundle_2026_12_22`, `model_fingerprint_2026_12_22`, `no_read_adds_a_file_to_a_designated_model_2026_12_25`, `normal_label_revision`, `normal_label_upgrade`, `one_verdict_at_every_exit`, `open_request_2026_12_24`, `operating_model`, `operations_criterion`, `orientation_check_in_background_2026_12_23`, `pass_progress`, `pass_releases_2026_12_25`, `patch_classification`, `photo_hold_gap_2026_12_22`, `record_recovery_2026_12_23`, `region_hidden`, `review_astra_walk_2026_12_19`, `review_claude_astra_fix_2026_12_22`, `review_claude_astra_round2_2026_12_22`, `review_claude_guard_2026_12_22`, `review_claude_perf_2026_12_22`, `review_security_fixes_2026_12_17`, `review_security_second_2026_12_19`, `review_upgrade`, `scale_requests_2026_12_29`, `second_opinion_in_review_2026_12_23`, `seen_values_2026_12_24`, `start_folders_2026_12_24`, `team_assistant`, `undo_recorded_as_disagreement`, `v2_explanations`, `v2_training_options`, `waiting_pass_outputs_2026_12_22`, `waiting_passes_have_a_place_2026_12_25`, `weak_model_no_pass_2026_12_25`

mvg browser — `assistant-keys`, `assistant-start`, `same-place`, `crosscheck-review-guard`, `review-steady`, `manual-capture`. mvg http — `criterion-change`.

</details>
