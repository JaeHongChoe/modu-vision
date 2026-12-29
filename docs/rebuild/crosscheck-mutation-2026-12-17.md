# 교차 검증: 시험이 망가진 안전 코드를 실제로 잡는가 (변이 시험)

2026년 12월 17일 · 기준 커밋 `bebc79127` · 다른 모델 계열의 독립 검증자가 수행했습니다. 제품 코드는 바꾸지 않았고, 추가한 것은 시험뿐입니다. 같은 날 이어서 한 후속 작업(13차)은 "후속 작업 (13차)" 절과 부록 C에 있습니다.

## 한 장 요약

- **백엔드.** 안전에 중요한 서버 모듈 18개에 한 줄 고장 209개를 넣었습니다. 기존 시험이 잡은 것은 142개(68%)입니다. 나머지 67개 가운데 55개는 불량이 합격하거나 놓친 불량이 가려지거나 안전 상태를 잘못 보이는 고장이어서, 이를 잡는 시험 51개를 `backend/tests/test_crosscheck_mutation_2026_12_17.py`에 추가했고 서버에서 각 시험이 해당 고장을 잡는 것을 확인했습니다. 새 시험 가운데 A01·A02·S03·DR06·V07을 겨눈 시험은, 전체 시험으로 다시 고르거나 처음 실패를 살펴본 결과 기존 시험도 잡는 고장이어서 겹치는 방어로 남습니다. 9개는 동작이 같거나 다른 방어가 겹치거나 안전 쪽으로만 바뀌는 고장이고, 3개는 시험 없이 남겼습니다(모두 minor). **13차 후속 작업에서 시험 10개를 더해 67개 중 65개를 잡고, 남은 2개(V12, F33)는 동등 변이로 확인했습니다. 전체로는 209개 중 207개입니다.**
- **가장 위험했던 공백.** 위치 근거가 확인되지 않은 검출 모델이 아무것도 찾지 못한 사진을 폴더 검사에서 합격시키는 고장(T03), 학습형 화질 개선을 거친 사진의 자동 합격(T06), 사람이 불합격으로 확정한 같은 부품이 라인에서 근거가 바뀐 뒤 합격하는 고장(LI03), 현장 근거로 쓸 수 없는 점수의 합격(I23, LI04), 판정 기준을 바꾸기 전에 받은 예외의 재사용(R01)을 기존 시험이 하나도 잡지 못했습니다.
- **웹.** 안전에 중요한 화면 동작 18가지에 넣은 변이 21개 중 18개를 기존 시험이 잡았습니다. 남은 3개(라인 재검 두 번 누르기, 고정 평가셋 비교 필요 시 지정 단추, 중지 중 기준 완화 저장)는 서버가 따로 막거나 팀 서버 시험만 확인합니다. **13차에서 실제 백엔드 브라우저 시나리오 3개를 추가해 세 변이를 모두 잡습니다.**
- **제품 결함(blocker)은 찾지 못했습니다.** 발견 사항은 모두 "그 줄이 망가져도 시험이 모르는" 공백이며 major 19건, minor 11건입니다.
- **약한 시험.** 단언이 없는 시험 2개, 어떤 판정이어도 통과하는 단언 2곳, 제품에 없는 문구를 부정하는 실패할 수 없는 단언 6줄, 실제 백엔드 묶음 안에서 판정·근거 상태를 꾸미는 파일 5개를 찾았습니다. **13차에서 모두 고쳤습니다.** 꾸민 응답은 서버가 만든 상태로 바꿨고, 이 시험의 경로로 서버가 만들 수 없는 응답 모양만 이유를 적어 남겼습니다. 실제 서버로 바꾸자, 꾸민 응답에 기대 통과하던 단언 하나(다른 모델의 중지를 가리킬 때 중지 당시 수)가 실제 동작과 달랐습니다. 이는 제품 결함이 아니라 시험의 잘못된 기대였습니다.
- **실행 기록.** 이 브랜치에는 시험을 추가하거나 고친 커밋 13개와 이 보고서 커밋이 있고, 제품 코드는 바꾸지 않았습니다. 개발 서버에서 백엔드 전체 시험(`scripts/rebuild/run_backend_tests.sh`, 8조각, 서버 부하로 약 85분)을 돌린 결과 9,131개 통과, 64개 건너뜀, 5개 실패였고 새 시험 51개는 모두 통과했습니다. 실패한 5개는 `backend/tests/test_service_s1_01.py::test_renderer_fixture_loads_real_trace_dependency_and_shared_api_instance`, `backend/tests/test_service_s1_01.py::test_renderer_discovery_candidates_commit_only_after_ui_acceptance`, `backend/tests/test_service_s1_01.py::test_renderer_request_captures_explicit_context_before_async_port_resolution`, `backend/tests/test_service_s1_01.py::test_renderer_socket_rebinds_only_committed_context_and_ignores_old_frames`, `backend/tests/test_source_ci_model_lanes.py::test_public_collection_excludes_existing_authentic_weight_qualifications`입니다. 모두 서버 체크아웃에 저장소 최상위 `node_modules`가 없어 `typescript`·`@opentelemetry/api`·`@playwright/test`를 찾지 못한 것이었고, `npm ci`로 설치한 뒤 이 5개와 줄 기록 중에만 실패한 `backend/tests/test_service_s6_01.py::test_inventory_separates_first_party_dependencies_weights_trained_models_and_samples`를 다시 돌려 6개 모두 통과했습니다. 새 시험 파일은 마지막 시험 커밋에서 순서를 섞는 시드 5개(1, 7, 42, 1234, 99991)로 따로 돌려 매번 51개 통과했습니다. 웹은 변이 판정에 필요한 층(형 검사, vitest, `web/e2e`, `web/e2e-http/region.spec.ts`)만 돌렸고 `web/e2e-team`은 돌리지 않았습니다. 서버에서 시작한 변이 실행기·줄 기록·확인 실행·전체 시험 프로세스는 모두 끝났음을 확인했고, 마친 뒤 서버의 작업 사본과 임시 폴더를 지웠습니다. 13차의 실행 기록(`web/e2e-team` 포함)은 "후속 작업 (13차)" 절에 있습니다.

## 발견 사항

심각도는 제품 규칙(불량 부품은 절대 합격시키지 않는다, 과잉 불합격은 어느 정도 허용한다)을 먼저 적용해 매겼습니다. **blocker**는 지금 제품에서 불량이 합격할 수 있는 결함, **major**는 시험이 그 결함을 막지 못해 한 줄 고장으로 불량이 합격하거나 놓친 불량이 가려질 수 있는 상태, **minor**는 화면·기록의 오해나 방어가 겹쳐 있어 한 겹만 잃는 상태입니다. 이번 조사에서 제품 자체의 결함(blocker)은 찾지 못했습니다. 아래 major·minor는 모두 "시험이 고장을 잡지 못하던 자리"이며, 재현은 해당 변이를 넣었을 때 실패하는 시험입니다(이 브랜치에 추가, 현재 코드에서는 통과).

**재현 방법.** 부록 B에서 해당 id의 원래 코드를 바꾼 코드로 고친 뒤 표의 시험을 `pytest backend/tests/test_crosscheck_mutation_2026_12_17.py::<시험 이름>`으로 돌리면 실패하고, 되돌리면 통과합니다. 같은 고장에서 기존 시험(줄 기록으로 고른 시험, 부록 A)은 모두 통과했습니다. `server` 고정물을 쓰는 시험은 서버 앱 의존성이 필요해 개발 서버의 프로젝트 환경에서 돌렸습니다. m-01부터 m-11까지의 처리 결과는 "후속 작업 (13차)" 절에 있습니다.

| id | 심각도 | 위치 | 무슨 일이 생기나 | 재현 | 제안 | 이미 알려짐 |
|---|---|---|---|---|---|---|
| M-01 | major | `backend/api/v2/verdict.py:105`<br>`backend/api/v2/verdict.py:143` | 검증 결과에서 기준값과 같은 점수의 거짓 합격을 세지 않거나(V11), 검출 모델의 놓친 불량을 바닥값 근처에서 덜 셉니다(V14). 기준값이 올라가지 않거나 저장된 평가의 놓친 수가 줄어 자동 합격이 열릴 수 있습니다. | 부록 B의 고장을 넣으면 기존 시험이 모두 통과합니다. V11 → `test_a_false_pass_scored_exactly_at_the_default_cutoff_raises_the_cutoff`<br>V14 → `test_detection_box_exactly_at_the_review_floor_goes_to_review` | 경계값(`>=`)과 바닥값 바로 아래 점수를 넣은 시험을 유지합니다. | 없음 |
| M-02 | major | `backend/api/v2/sequential_gate.py:22` | 순차 검정이 추가로 필요한 불량 수를 셀 때 놓친 불량을 잡은 것으로 셉니다(S04). 필요한 불량 수가 줄어 자동 합격이 근거보다 일찍 열립니다. | 부록 B의 고장을 넣으면 기존 시험이 모두 통과합니다. S04 → `test_sequential_extra_defects_needed_reach_the_target_exactly` | 놓친 불량이 있을 때 필요한 수를 고정한 시험을 유지합니다. | 없음 |
| M-03 | major | `backend/api/v2/classification_gate.py:61`<br>`backend/api/v2/classification_gate.py:88`<br>`backend/api/v2/classification_gate.py:97` | 분류 관문이 예측에 실패한 불량 묶음을 잡은 것으로 세거나(C03), 독립 불량이 하나도 없을 때 자동 합격을 열거나(C04), 정상 이름표가 둘인데 학습 기준값을 그대로 씁니다(C05). | 부록 B의 고장을 넣으면 기존 시험이 모두 통과합니다. C03 → `test_a_defect_group_with_a_failed_prediction_is_not_counted_as_caught`<br>C04 → `test_no_independent_defect_group_keeps_automatic_pass_closed`<br>C05 → `test_a_second_normal_class_withholds_the_binary_training_cutoff` | 세 경우를 각각 넣은 시험을 유지합니다. | 없음 |
| M-04 | major | `backend/api/v2/field_evidence.py:152`<br>`backend/api/v2/field_evidence.py:296`<br>`backend/api/v2/field_evidence.py:306`<br>`backend/api/v2/inspection_region.py:454` | 현장 근거 판단에서 지정되지 않은 모델(F04), 다른 근거에 준 서명(F05), 철회된 관리자 예외(F21), 판정 기준을 바꾸기 전에 받은 예외(R01)가 자동 합격을 허가합니다. | 부록 B의 고장을 넣으면 기존 시험이 모두 통과합니다. F04 → `test_field_evidence_of_a_model_that_is_no_longer_designated_never_authorizes_a_pass`<br>F05 → `test_an_override_authorizes_only_the_exact_evidence_it_was_given_for`<br>F21 → `test_a_withdrawn_manager_exception_no_longer_releases_automatic_pass`<br>R01 → `test_an_approval_given_under_an_earlier_pass_rule_no_longer_releases_automatic_pass` | 허가 조건마다 반대 사례를 넣은 시험을 유지합니다. | 없음 |
| M-05 | major | `backend/api/v2/field_evidence.py:206`<br>`backend/api/v2/field_evidence.py:729` | 표본 밖에서 확인된 놓친 불량이 이후의 잡은 불량으로 상쇄되어 중지가 풀리거나(F09), 무표본으로도 합격한 부품의 불량 확인이 잡은 불량으로 세어집니다(F29). 놓친 불량이 가려집니다. | 부록 B의 고장을 넣으면 기존 시험이 모두 통과합니다. F09 → `test_a_miss_outside_the_audit_sample_cannot_be_outgrown_by_later_catches`<br>F29 → `test_a_part_that_also_passed_unsampled_is_not_counted_as_a_caught_defect` | 표본 밖 놓침과 무표본 합격 묶음을 넣은 시험을 유지합니다. | 없음 |
| M-06 | major | `backend/api/v2/field_evidence.py:468`<br>`backend/api/v2/field_evidence.py:478` | 재지정 전에 받은 사진이 새 기간의 표본에 들어가거나(F15), 지정되지 않은 모델이 채점한 사진이 그 모델의 현장 근거로 세어집니다(F16). 근거가 부풀어 자동 합격이 일찍 열립니다. | 부록 B의 고장을 넣으면 기존 시험이 모두 통과합니다. F15 → `test_a_photo_received_before_redesignation_is_held_even_when_the_new_period_is_open`<br>F16 → `test_photos_scored_by_a_model_that_is_not_designated_never_count_as_its_field_evidence` | 두 경우를 넣은 시험을 유지합니다. | 없음 |
| M-07 | major | `backend/api/v2/field_evidence.py:395`<br>`backend/api/v2/field_evidence.py:396`<br>`backend/api/v2/inspection.py:649`<br>`backend/api/v2/line_inference.py:293` | 잘린 상자 목록이나 모르는 분류 결과를 유효한 현장 점수로 받고(F23, F24), 폴더·실시간 검사(I23)와 라인(LI04)에서 그런 사진이 현장 표본 배정 없이, 또는 배정을 받아 자동 합격합니다. | 부록 B의 고장을 넣으면 기존 시험이 모두 통과합니다. F23 → `test_truncated_or_unknown_class_results_are_not_valid_field_scores`<br>F24 → `test_truncated_or_unknown_class_results_are_not_valid_field_scores`<br>I23 → `test_a_folder_pass_whose_score_cannot_count_as_field_evidence_is_held_under_a_field_rule`<br>LI04 → `test_a_line_pass_whose_score_cannot_count_as_field_evidence_is_held_under_a_field_rule` | 점수 유효성 함수와 두 호출부를 각각 확인하는 시험을 유지합니다. | 없음 |
| M-08 | major | `backend/api/v2/designation.py:936`<br>`backend/api/v2/designation.py:938`<br>`backend/api/v2/designation.py:1120` | 서면 사유 없는 관리자 예외(D05)나 다른 모델에 준 허용(D06)이 이 모델의 자동 합격을 엽니다. 운영 근거 화면은 기준이 보류인데도 현장 정책을 열림으로 보입니다(D20). | 부록 B의 고장을 넣으면 기존 시험이 모두 통과합니다. D05 → `test_manager_exception_needs_a_written_reason_and_an_override_needs_this_model`<br>D06 → `test_manager_exception_needs_a_written_reason_and_an_override_needs_this_model`<br>D20 → `test_the_operating_evidence_view_reports_a_held_pass_criterion_as_held` | 사유 공백·다른 모델·보류 기준을 넣은 시험을 유지합니다. | 없음 |
| M-09 | major | `backend/api/v2/designation.py:409`<br>`backend/api/v2/designation.py:879` | 점수가 없는 이상 탐지 불량(D10)이나 측정하지 않은 시험용 불량(D12)을 빼고 저장된 평가를 계산해, 놓친 수를 모르는 평가가 "놓친 불량 0"으로 보입니다. | 부록 B의 고장을 넣으면 기존 시험이 모두 통과합니다. D10 → `test_an_unscored_anomaly_defect_makes_the_stored_evaluation_unknown`<br>D12 → `test_an_unmeasured_held_out_defect_keeps_the_stored_evaluation_unknown` | 평가를 모름으로 두는 시험을 유지합니다. | 없음 |
| M-10 | major | `backend/api/v2/designation.py:713` | 지정 쓰기가 미리 보기 중에 다른 관리자가 바꾼 운영 모델을 확인하지 않고 덮어씁니다. | 부록 B의 고장을 넣으면 기존 시험이 모두 통과합니다. D14 → `test_designation_refuses_when_the_operating_model_changes_during_its_preview` | 미리 보기 중 변경을 끼워 넣는 시험을 유지합니다. | 없음 |
| M-11 | major | `backend/api/v2/inspection.py:257`<br>`backend/api/v2/inspection.py:602`<br>`backend/api/v2/inspection.py:678`<br>`backend/api/v2/inspection.py:693`<br>`backend/api/v2/line_inference.py:260` | 검사 중 철회된 예외로 계속 합격하거나(I01), 재진입 기간에 현장 정책이 없는 모델이 합격하거나(I02), 시험 실행이 사진을 합격시키거나(I06), A→B→A 재지정(I20)이나 같은 모델 재지정(LI17, 라인)을 알아채지 못합니다. | 부록 B의 고장을 넣으면 기존 시험이 모두 통과합니다. I01 → `test_an_override_revoked_while_a_run_is_scoring_holds_the_pass`<br>I02 → `test_a_pass_during_the_reentry_period_is_held_even_without_a_field_policy`<br>I06 → `test_a_trial_run_never_passes_a_photo`<br>I20 → `test_redesignating_the_same_model_during_a_run_counts_as_a_designation_change`<br>LI17 → `test_a_line_photo_scored_across_a_redesignation_of_the_same_model_goes_to_a_person` | 검사 중 상태를 바꾸는 시험을 유지합니다. | 없음 |
| M-12 | major | `backend/api/v2/inspection.py:1241` | 처리하지 못한 사진의 옛 합격 확정이 읽기 결과에 그대로 나와, 기록·내보내기에서 그 부품이 합격으로 보입니다. | 부록 B의 고장을 넣으면 기존 시험이 모두 통과합니다. I17 → `test_a_failed_photo_is_never_emitted_with_an_old_pass_decision` | 실패 사진의 옛 합격을 지우는 시험을 유지합니다. | 없음 |
| M-13 | major | `backend/api/v2/inspection_evidence.py:31`<br>`backend/api/v2/inspection_evidence.py:54`<br>`backend/api/v2/inspection_evidence.py:59`<br>`backend/api/v2/inspection_evidence.py:100` | 이월용 지문이 모델 실행 정보 없이 만들어지거나(E08), 고정한 기준·영역 상태를 빼거나(E10), 시험 실행의 영역 판정을 운영 검사로 옮기거나(E11), 심볼릭 링크 모델 파일을 믿어(E12) 다른 근거에 사람의 옛 판정이 이월됩니다. | 부록 B의 고장을 넣으면 기존 시험이 모두 통과합니다. E08 → `test_carry_evidence_needs_a_runtime_identity_and_covers_the_policy_state`<br>E10 → `test_carry_evidence_needs_a_runtime_identity_and_covers_the_policy_state`<br>E11 → `test_region_decisions_from_a_trial_run_are_not_carried_into_an_operating_inspection`<br>E12 → `test_a_symlinked_model_file_has_no_runtime_identity` | 지문 구성과 이월 조건을 확인하는 시험을 유지합니다. | 없음 |
| M-14 | major | `backend/api/v2/inspection_region.py:330`<br>`backend/api/v2/inspection_region.py:334`<br>`backend/api/v2/inspection_region.py:434`<br>`backend/api/v2/inspection_region.py:477` | 다른 검사 영역으로 시작한 검사가 합격하거나(R03), 영역 재평가가 고정 답안과 사진별·전체 놓침을 대조하지 않거나(R07, R08), 자동 합격 중지 중에도 예외·최소 불량 수 낮추기를 승인합니다(R11). | 부록 B의 고장을 넣으면 기존 시험이 모두 통과합니다. R03 → `test_a_run_admitted_under_another_inspection_region_is_held`<br>R07 → `test_a_region_reevaluation_must_agree_with_the_frozen_answers_on_every_miss`<br>R08 → `test_a_region_reevaluation_must_agree_with_the_frozen_answers_on_every_miss`<br>R11 → `test_relaxing_the_criterion_is_refused_while_the_model_is_stopped` | 영역 교차와 재평가 대조, 중지 중 승인 거절을 확인하는 시험을 유지합니다. | 없음 |
| M-15 | major | `backend/api/v2/drift.py:132`<br>`backend/api/v2/drift.py:133`<br>`backend/api/v2/drift.py:146`<br>`backend/api/v2/drift.py:155`<br>`backend/api/v2/drift.py:158` | 변화 감지가 합격→불합격 비율의 분모에 재검 사진을 넣거나(DR01) 점수 없는 놓침을 빼고(DR08), 한도의 1.5배에서만 경보하거나(DR02), 어두워지는 쪽 변화를 놓치거나(DR03), 확인된 합격이 없는 날을 정상으로 보입니다(DR04). 놓친 불량이 가려집니다. | 부록 B의 고장을 넣으면 기존 시험이 모두 통과합니다. DR01 → `test_drift_pass_to_fail_rate_counts_only_model_passes_and_keeps_unscored_misses`<br>DR02 → `test_drift_alerts_just_above_the_limit_and_for_inputs_that_drift_downwards`<br>DR03 → `test_drift_alerts_just_above_the_limit_and_for_inputs_that_drift_downwards`<br>DR04 → `test_drift_day_without_reviewed_passes_is_unknown_and_limits_stay_within_range`<br>DR08 → `test_drift_pass_to_fail_rate_counts_only_model_passes_and_keeps_unscored_misses` | 각 계산을 숫자로 고정한 시험을 유지합니다. | 없음 |
| M-16 | major | `backend/api/v2/calibration.py:167`<br>`backend/api/v2/calibration.py:302` | 보정이 합격 기준값과 같은 점수의 확정 불량에 기준값을 올리지 않거나(K01), 학습·평가에 쓴 사진을 확인 건수에 넣습니다(K08). | 부록 B의 고장을 넣으면 기존 시험이 모두 통과합니다. K01 → `test_a_confirmed_defect_scored_exactly_at_the_pass_cutoff_raises_it`<br>K08 → `test_a_photo_the_model_was_trained_or_evaluated_on_is_not_a_calibration_confirmation` | 경계값과 제외 사진을 넣은 시험을 유지합니다. | 없음 |
| M-17 | major | `backend/api/v2/line_inference.py:195`<br>`backend/api/v2/line_inference.py:211`<br>`backend/api/v2/line_inference.py:286`<br>`backend/api/v2/line_inference.py:416` | 라인 판정이 자동 합격 개방 여부를 모르는 정책에서 합격하거나(LI01), 채점 중 철회된 예외로 합격하거나(LI02), 사람이 불합격으로 확정한 같은 사진을 근거가 바뀐 뒤 합격시키거나(LI03), 운영 모델이 바뀐 뒤 같은 요청 키에 옛 합격을 돌려주거나(LI11), 현장 표본으로 뽑힌 사진에 이월 판정을 남깁니다(LI16). | 부록 B의 고장을 넣으면 기존 시험이 모두 통과합니다. LI01 → `test_a_line_pass_is_held_when_the_policy_does_not_say_automatic_pass_is_open`<br>LI02 → `test_a_line_pass_is_held_when_the_override_is_revoked_while_scoring`<br>LI03 → `test_a_line_photo_a_person_rejected_is_never_passed_when_its_evidence_changed`<br>LI11 → `test_a_replayed_line_pass_of_a_model_no_longer_designated_is_refused`<br>LI16 → `test_a_line_audit_sample_is_reviewed_even_when_an_earlier_decision_exists` | 라인 경로마다 시험을 유지합니다. | 없음 |
| M-18 | major | `backend/api/v2/routes.py:2841`<br>`backend/api/v2/routes.py:2897` | 위치 근거가 확인되지 않은 검출 모델이 상자를 찾지 못한 사진을 합격시키거나(T03), 학습형 화질 개선을 거친 사진이 자동 합격합니다(T06). 폴더·실시간·한 장 검사에는 이 줄 외의 보류가 없습니다. | 부록 B의 고장을 넣으면 기존 시험이 모두 통과합니다. T03 → `test_an_empty_detection_is_held_while_localization_evidence_is_unverified`<br>T06 → `test_a_photo_scored_after_a_learned_enhancement_never_passes_automatically` | 두 보류를 확인하는 시험을 유지합니다. | 없음 |
| M-19 | major | `backend/api/v2/legacy_inputs.py:137`<br>`backend/api/v2/photo_format.py:10`<br>`backend/api/v2/photo_format.py:38` | 16비트 컬러 TIFF를 8비트 RGB로 읽어 검사하거나(P02), 색인에 없는 프레임이 든 카메라 미리보기 파일을 한 장으로 받거나(P05), 읽을 수 없는 옛 사진이 한 장이면 학습을 막지 않습니다(P11). 낮은 비트에만 보이는 흠이 사라진 사진으로 판정·학습합니다. | 부록 B의 고장을 넣으면 기존 시험이 모두 통과합니다. P02 → `test_a_sixteen_bit_colour_tiff_is_refused_before_it_is_read_as_eight_bit_rgb`<br>P05 → `test_a_camera_preview_file_with_an_unlisted_extra_frame_is_not_one_photo`<br>P11 → `test_a_single_unreadable_legacy_photo_stops_training` | 직접 만든 파일 머리와 경계값 시험을 유지합니다. | 관련: P723(16비트 판독 수정), RA2-C01(카메라 미리보기 MPO). 해당 분기의 시험 공백은 기록 없음 |
| m-01 | minor | `backend/api/v2/line_inference.py:513` | 라인 재검 확정이 다른 검토자가 맡은 건을 막지 않습니다. 판 번호 비교는 남아 있어 덮어쓰기는 막히지만 배정이 무시됩니다. | 부록 B의 고장을 넣으면 기존 시험이 모두 통과합니다. LI13: 새 시험 없음 | 다른 검토자 배정으로 `confirm_line`을 부르는 시험을 추가합니다. | 없음 |
| m-02 | minor | `backend/api/v2/calibration.py:699` | 운영 모델이 아닌 모델에도 보정 미리 보기를 내줍니다. 적용은 `_proposal_for_write`가 409 `designation_changed`로 거절하므로 기준은 바뀌지 않습니다. | 부록 B의 고장을 넣으면 기존 시험이 모두 통과합니다. K06: 새 시험 없음 | 지정되지 않은 모델의 미리 보기가 `not_designated`인지 확인하는 시험을 추가합니다. | 없음 |
| m-03 | minor | `backend/api/v2/drift.py:247` | 운영 모델이 아닌 모델에 대해서도 변화 감지 경보를 대기열에 넣습니다(잡음). | 부록 B의 고장을 넣으면 기존 시험이 모두 통과합니다. DR09: 새 시험 없음 | 운영 모델이 바뀐 뒤 경보가 생기지 않는지 확인하는 시험을 추가합니다. | 없음 |
| m-04 | minor | `web/src/screens/inspection/LineReview.tsx:94` | 라인 재검의 합격 확정이 첫 누름에 기록되는 고장(W15)을 형 검사·단위·가짜 어댑터·실제 백엔드 시험이 모두 통과합니다. 팀 서버 시험만 두 번 누르기를 확인합니다. | 웹 변이 W15(웹 결과 표). `web/e2e-team/line-review.spec.ts:147-156`만 이 동작을 봅니다. | 실제 백엔드 묶음(`web/e2e-http`)에 라인 재검 확정 시나리오를 추가합니다. | 없음 |
| m-05 | minor | `web/src/screens/operation/DesignateDialog.tsx:186` | 고정 평가셋 비교가 필요한데 지정 단추가 켜지는 고장(W16)을 어느 시험도 잡지 않습니다. 서버가 409 `field_comparison_required`로 거절합니다. | 웹 변이 W16. 가짜 어댑터는 `fieldComparisonRequired: false`로 고정되어 있습니다. | 가짜 어댑터에 비교 필요 상태를 추가하고 단추 비활성을 확인합니다. | 없음 |
| m-06 | minor | `web/src/screens/operation/CriterionEditor.tsx:265` | 중지·영역 보류 중에 기준 완화를 저장할 수 있게 되는 고장(W17)을 시험이 잡지 않습니다. 서버가 409 `limitation_changed`로 거절합니다. | 웹 변이 W17. `web/e2e-http/region.spec.ts`의 저장 비활성 단언은 다른 조건으로도 참입니다. | 다른 비활성 조건이 모두 풀린 상태에서 이 조건 하나로 저장이 막히는지 확인합니다. | 없음 |
| m-07 | minor | `web/e2e/field-evidence.spec.ts:135`<br>`web/e2e-http/operation-review-order.spec.ts:93`, `:118`<br>`web/e2e-http/journey.spec.ts:1140`<br>`web/e2e-http/evaluation-figures.spec.ts:268`<br>`web/e2e-http/apply.spec.ts:355` | `not.toContainText`의 문구가 제품 어디에도 없어 실패할 수 없는 단언 6줄입니다. 첫 줄은 무작위 표본에서 모델 판정을 감추는지 보는 단언인데 실제 문장과 다릅니다. | 각 문구를 `web/src`, `backend` 전체에서 검색하면 나오지 않습니다(아래 "실패할 수 없는 단언" 표). | 제품이 실제로 쓰는 문장(예: `web/src/messages.routing.ts:22`)을 단언하거나 문구 상수를 가져와 씁니다. | 같은 종류만: review-polish-ops 시험 결함 메모(항상 참인 `toBeGreaterThanOrEqual(0)` 9곳). 이 6줄은 기록 없음 |
| m-08 | minor | `web/e2e-http/operation-reentry.spec.ts`, `operation-samples.spec.ts`, `operation.spec.ts`, `criterion-change.spec.ts:611`, `setting-criteria.spec.ts:26` | 실제 백엔드 묶음 안에서 재진입 근거·표본 기한·자동 불합격 중지·기준 판 번호를 꾸민 응답으로 바꿉니다. 서버가 그 상태를 내지 못하게 바뀌어도 이 시험들은 통과합니다. | `route.fulfill` 호출과 꾸민 필드(아래 "실제 백엔드 시험 안에서 서버 응답을 꾸미는 시험" 표). | 꾸민 필드마다 서버가 그 조합을 낸다는 백엔드 시험을 짝지어 두거나, 백엔드 시험 응답 사본을 고정 자료로 씁니다. | 일부: review-polish-ops R3(`queue-recovery`, `admin-recovery`, `backup-status`). 판정 상태를 꾸미는 5개 파일은 기록 없음 |
| m-09 | minor | `backend/tests/test_api_v2.py:213`<br>`backend/tests/test_api_v2_detection.py:102` | 단일 사진 판정이 `OK`, `NG`, `REVIEW` 중 무엇이어도 통과하는 단언입니다. 보류 중인 모델의 합격이 재검으로 바뀌는지는 이 단언이 보지 않습니다. | 해당 줄을 읽으면 됩니다. | 준비한 사진과 정책에서 나와야 하는 판정 하나를 단언합니다. | 없음 |
| m-10 | minor | `backend/tests/test_automl_trainer.py:228`<br>`backend/tests/test_device.py:138` | 단언이 없어 예외만 없으면 통과하는 시험입니다(안전 모듈 밖). | 해당 함수에 `assert`·`pytest.raises`가 없습니다. | 학습률 값과 캐시 상태를 확인합니다. | 없음 |
| m-11 | minor | `backend/api/v2/model_timing.py:331` (`after_training`), 시험 고정물 `server` | 학습이 끝나면 시작되는 처리 시간 측정이 백그라운드 스레드에서 시험이 끝난 뒤에도 이어집니다. 다음 시험이 `routes._predict`를 바꿔 두면 이 스레드가 바꾼 함수를 앞 시험 프로젝트의 상태로 부릅니다. 이 브랜치의 시험 두 개가 이 때문에 순서에 따라 실패했고, 고쳐서 커밋했습니다. | 두 모델을 학습하는 `test_designation_refuses_when_the_operating_model_changes_during_its_preview` 바로 뒤에 `routes._predict`를 바꾸는 시험을 두면, 그 시험의 요청보다 먼저 바꾼 함수가 6~8번 불렸습니다(개발 서버, 순서 고정, 3회 중 2회). | `server` 고정물의 정리 단계에서 `model_timing._background` 작업이 끝나기를 기다리거나, 시험에서는 학습 뒤 측정을 끕니다. | 없음 |

## 방법

- **고른 기준.** 무작위가 아니라 고장이 났을 때 불량이 합격하거나 놓친 불량이 가려지는 정도로 골랐습니다. 비교 방향 뒤집기와 경계 하나 어긋나기(`>=`→`>`), 지킴 조건 빼기, 허용하는 기본값 돌려주기, 판(revision) 확인 무시, 잠금 건너뛰기, 증거 수 부풀리기를 판정·기준·자동 합격 조건·지정·재검 확정·검사 이월·검사 영역·표본/근거 요건·변화 감지와 자동 중지·라인 추론 관문·입력 형식 검사 모듈에 나눠 넣었습니다.
- **백엔드 변이 209개.** 모듈별 개수는 아래 표에 있습니다. 각 변이는 원본에서 한 번만 나타나는 문자열을 바꾸는 한 줄 고장이며, 문법 검사를 통과한 것만 돌렸습니다.
- **어디서 돌렸나.** 개발 서버의 작업 폴더 안에 이 브랜치를 복사한 사본 4~8개를 만들어, 사본 하나에 변이 하나를 넣고 시험을 돌린 뒤 원래 바이트로 되돌리고 SHA-256으로 확인했습니다. 작업 트리와 서버 체크아웃에는 변이를 넣지 않았고, 매 실행 끝에 사본과 체크아웃의 대상 파일 50여 개를 바이트 단위로 비교해 남은 변이가 없음을 확인했습니다(모든 실행에서 `dirty=[]`).
- **어떤 시험으로 판정했나.** (1) 대상 모듈을 부르는 시험 파일 50개(시험 2,299개)를 한 번 돌리며, 파이썬 내장 `sys.monitoring`으로 시험마다 대상 모듈의 어느 줄이 실행되는지 기록했습니다. (2) 변이마다 그 줄을 실행하는 시험만 골라 돌렸습니다(`-x`, 첫 실패에서 중단). 시험이 실패하면 같은 시험 묶음을 변이 없이 다시 돌려 통과하는지 확인해, 순서 의존으로 생긴 가짜 "잡힘"을 걸렀습니다. (3) 살아남은 변이와 어떤 시험도 그 줄을 실행하지 않은 변이 72개는 백엔드 시험 전체(시험 파일 564개 중 557개, 시험 9,124개)를 같은 방식으로 한 번 더 기록해 다시 고르고, (2)에서 이미 돌린 시험을 뺀 나머지를 돌렸습니다. 빠진 7개 파일은 이 브랜치의 새 시험 파일과, 하위 프로세스를 죽이고 다시 띄우는 수용 시험 6개 파일(`test_acceptance_disk_faults.py`, `test_acceptance_gpu_loss.py`, `test_acceptance_inspection_ids.py`, `test_acceptance_kill_backup.py`, `test_acceptance_kill_exclude.py`, `test_acceptance_kill_import.py`)입니다. 이 6개 파일은 줄 기록을 켜면 50분 제한을 넘겼습니다. 줄 기록 중 실패한 기존 시험 6개(안전 모듈 밖, 렌더러·의존성 목록·공개 수집 시험)도 고를 대상에서 뺐습니다. 모듈 최상위 상수나 요청 모델의 필드 정의처럼 가져올 때만 실행되는 줄(S03, DR06)은 시험별 줄 기록으로는 그 값을 쓰는 시험을 다 고를 수 없으므로, 그 모듈의 줄을 하나라도 실행하는 시험 전체로 돌렸습니다.
- **시험 순서.** 개발 서버 환경에는 `pytest-randomly`가 있어 실행마다 시험 순서가 섞입니다. 그래서 (2)·(3)에서 잡힘이 나오면 변이 없이 같은 시험 묶음을 다시 돌려 통과하는지 확인했습니다. 새 시험이 변이를 잡는지는 순서를 고정하고(`-p no:randomly`) 그 변이를 위해 쓴 시험만 돌려 확인했습니다. 처음에 새 시험 파일 전체를 섞인 순서로 돌렸을 때는 다른 시험이 먼저 실패해 어느 시험이 잡았는지 잘못 기록된 경우가 있었고, 그 과정에서 순서에 따라 흔들리는 새 시험 두 개를 찾아 고쳤습니다(m-11).
- **판정.** 시험이 하나라도 실패하면 "잡힘", 모두 통과하면 "살아남음"입니다. 살아남은 변이는 코드를 읽어 (a) 동작이 같아 어떤 시험으로도 잡을 수 없는 변이(동등), (b) 다른 방어가 겹쳐 결과가 같은 변이, (c) 불합격·재검 쪽으로만 바뀌는 변이(안전 방향), (d) 불량이 합격하거나 놓친 불량이 가려질 수 있는 변이로 나눴습니다. (d)와 화면에 안전 상태를 잘못 보이는 변이에는 이를 잡는 시험을 `backend/tests/test_crosscheck_mutation_2026_12_17.py`에 추가하고, 그 시험이 해당 변이를 실제로 잡는지 서버에서 다시 확인했습니다.
- **웹 변이 21개.** 안전에 중요한 웹 동작 18가지(눌러서는 안 되는 확정 단추, 보여야 하는 경고, 반올림으로 사라지면 안 되는 숫자)에 변이 21개를 넣고 형 검사(`tsc`) → 단위 시험(vitest 191개 파일) → 가짜 어댑터 브라우저 시험(`web/e2e`) → 필요한 경우 실제 백엔드 브라우저 시험(`web/e2e-http`) 순으로 돌렸습니다. 형 검사에서 걸리는 변이는 무효로 보고 형을 지키는 형태로 다시 써서 돌렸습니다.
- **처음 계획과 달라진 점.** 처음에는 변이마다 지정 시험 파일 전체를 돌렸으나 공유 서버의 부하가 40을 넘어(최대 49) 일꾼을 8에서 4로 줄였고, 그래도 변이 하나에 4분 이상 걸려 줄 기록으로 시험을 고르는 방식으로 바꿨습니다. 처음 방식으로 끝난 변이 9개의 결과는 표에 그대로 반영했습니다.

## 백엔드 결과

줄 기록으로 고른 기존 시험과, 살아남은 변이에 대해서는 백엔드 시험 전체(시험 파일 564개 중 557개)의 줄 기록으로 다시 고른 기존 시험으로 판정했습니다. "새 시험으로 잡음"은 기존 시험이 모두 통과한 변이를 이 브랜치의 새 시험이 잡은 경우입니다(서버에서 순서를 고정하고 그 변이를 위해 쓴 시험만 돌려 확인).

| 모듈 | 변이 | 기존 시험이 잡음 | 새 시험으로 잡음 | 동등·다른 방어·안전 방향 | 남음 |
|---|---:|---:|---:|---:|---:|
| `anomaly.py` | 2 | 2 | 0 | 0 | 0 |
| `calibration.py` | 12 | 9 | 2 | 0 | 1 |
| `classification_gate.py` | 9 | 6 | 3 | 0 | 0 |
| `designation.py` | 24 | 17 | 6 | 1 | 0 |
| `drift.py` | 10 | 4 | 5 | 0 | 1 |
| `field_evidence.py` | 35 | 23 | 9 | 3 | 0 |
| `inspection.py` | 22 | 15 | 6 | 1 | 0 |
| `inspection_evidence.py` | 12 | 8 | 4 | 0 | 0 |
| `inspection_region.py` | 15 | 10 | 5 | 0 | 0 |
| `legacy_inputs.py` | 4 | 3 | 1 | 0 | 0 |
| `line_inference.py` | 17 | 9 | 7 | 0 | 1 |
| `localization_gate.py` | 4 | 4 | 0 | 0 | 0 |
| `original_input.py` | 3 | 3 | 0 | 0 | 0 |
| `photo_format.py` | 6 | 3 | 2 | 1 | 0 |
| `review_claims.py` | 7 | 6 | 0 | 1 | 0 |
| `routes.py` | 6 | 3 | 2 | 1 | 0 |
| `sequential_gate.py` | 4 | 3 | 1 | 0 | 0 |
| `verdict.py` | 17 | 14 | 2 | 1 | 0 |
| 합계 | 209 | 142 | 55 | 9 | 3 |

**참고.**

- (2)에서 어떤 시험도 실행하지 않은 줄 3곳(I01 검사 중 예외 철회 재확인, LI03 라인에서 사람의 불합격 확정 뒤 근거 변경, T06 학습형 화질 개선 뒤 자동 합격 보류)은 (3)의 전체 시험 줄 기록에서도 실행하는 시험이 없었습니다. 줄 기록에서 빠진 수용 시험 6개 파일을 빼면, 이 브랜치 전에는 이 세 줄을 지나는 시험이 하나도 없었습니다.
- (3)에서 기존 시험이 새로 잡은 변이는 5개입니다. A01·A02는 `test_patchcore_policy.py`, S03은 `test_api_v2_report_cover.py`, D19는 `test_operations_criterion.py`, DR06은 `test_v2_drift.py`가 잡았고, 모두 변이 없이 다시 돌려 통과를 확인했습니다. 이 다섯 개는 발견 사항에서 뺐습니다. A01·A02·S03·DR06에는 (2)의 결과를 보고 새 시험을 먼저 썼으므로 그 새 시험은 겹치는 방어로 남습니다.
- P01은 (2)에서 살아남았고, (3)에서는 고른 기존 시험 303개가 30분 제한 안에 끝나지 않았습니다(시간 초과, 부록 A에는 (2)의 결과를 적었습니다). 코드를 읽고, 변이 상태에서도 16비트 TIFF와 16비트 PNG가 `unsupported_depth`로 거절되는 것을 확인해 "다른 방어"로 나눴습니다.
- V07(검출 상자 점수가 재검 바닥값과 정확히 같으면 합격)은 처음 방식에서 판정 모듈의 지정 시험 224개를 모두 통과했고, (2)에서 처음 실패한 시험은 웹 고정 자료가 서버 응답과 같은지 보는 `test_v2_evaluation_charts.py::test_web_fixture_is_the_servers_answer`였습니다. 고정 자료를 다시 만들면 고장과 함께 통과하게 되는 시험이므로, 경계값을 직접 단언하는 새 시험 `test_detection_box_exactly_at_the_review_floor_goes_to_review`를 추가했습니다.
- 순서가 섞이고 첫 실패에서 멈추므로, 부록 A의 "처음 실패한 시험"은 그 변이를 잡는 여러 시험 가운데 하나일 뿐입니다.

## 웹 결과

변이 21개 중 18개를 기존 시험이 잡았고 3개(W15, W16, W17)가 이 브랜치에서 돌린 모든 층을 통과했습니다. 세 개 모두 서버가 따로 막으므로(W16은 `field_comparison_required`, W17은 `limitation_changed`) 지금 불량이 합격하지는 않으며, W15는 팀 서버 시험(`web/e2e-team`)에만 덮여 있습니다.

| id | 위치 | 넣은 고장 | 결과 | 잡은 시험 또는 비고 |
|---|---|---|---|---|
| W01 | `web/src/domain/resultDecision.ts:22` | 검증 불량이 없는 모델을 결과 요약에서 '조건부'로 표시하지 않음 | 잡힘(단위) | `resultDecision.test.ts` › 놓친 불량이 있거나 비교할 불량이 없으면 조건부다 |
| W02 | `web/src/domain/resultDecision.ts:23` | 놓친 수를 모르는데 '지정 가능'으로 표시 | 잡힘(단위) | `resultDecision.test.ts` › 보류 중이거나 놓친 수를 모르면 지정할 수 있다고만 쓰지 않는다 |
| W03 | `web/src/domain/resultDecision.ts:34` | 공유 문구에서 99.96%를 100.0%로 반올림 | 잡힘(단위) | `resultDecision.test.ts` › 비율은 1보다 작으면 100%로 올리지 않는다 |
| W04 | `web/src/domain/thresholdText.ts:11` | 1 미만 기준(0.99999)을 100%로 표시 | 잡힘(단위) | `inspection.test.ts` › 1에 가까운 기준을 100%로 반올림하지 않는다 |
| W05 | `web/src/domain/thresholdText.ts:20` | 저장된 기준을 반올림해 복사(0.60015 → 0.6002) | 잡힘(단위) | `api/acceleration.test.ts` › 종류 분류, 미세한 차이, 경계와 처리 속도를 구별한다 |
| W06 | `web/src/domain/num.ts:16` | 분류 확신도를 정수 %로 반올림(99.86 → 100) | 잡힘(단위) | `assistant/timeline.test.ts` › 검증 결과와 판정을 합격/불합격/재검 용어로 말한다 |
| W07 | `web/src/domain/passEvidence.ts:23` | 관리자 허용이 있으면 모델 중지를 '허용됨'으로 표시 | 잡힘(단위) | `passEvidence.test.ts` › 예외는 지정된 같은 모델에서만 폴더 검사에 적용한다 |
| W08 | `web/src/domain/passEvidence.ts:38` | 지정 전 단일 사진 허용이 폴더 검사 보류도 푸는 것으로 처리 | 잡힘(단위) | 위와 같은 시험 |
| W09 | `web/src/domain/passEvidence.ts:43` | 미검 상한을 내림(5.04% → 5.0%) | 잡힘(단위) | `screens/result/PassEvidence.test.ts` › 다른 중지 사유가 있거나 놓친 불량이 있으면 새 불량 수만 채우라고 하지 않습니다 |
| W10 | `web/src/domain/passEvidence.ts:82` | 목표를 넘는 상한을 목표 안으로 표시 | 잡힘(단위) | `passEvidence.test.ts` › 숫자들은 서로 맞는다 |
| W11 | `web/src/domain/reviewOpinion.ts:98` | 모델이 판단하지 못한 사진의 합격 확정이 한 번 누르기로 끝남 | 잡힘(단위) | `reviewOpinion.test.ts` › 이상 점수가 두 경계 사이이면 불량이라고 단언하지 않으며 합격은 재확인한다 |
| W12 | `web/src/domain/reviewOpinion.ts:36` | 처리하지 못한 사진을 양품 쪽 의견으로 표시 | 잡힘(단위) | `reviewOpinion.test.ts` › 처리하지 못한 사진은 판단이 없고 합격에 한 번 더 누르기가 필요하다 |
| W13 | `web/src/screens/inspection/ReviewMode.tsx:434` | 불량 쪽 사진이 첫 누름에 합격 | 잡힘(가짜 어댑터 브라우저) | `web/e2e` 재검 화면 시험 묶음에서 1건 실패 |
| W14 | `web/src/screens/inspection/ReviewMode.tsx:370` | 처리하지 못한 사진에 합격·불합격 단추 제공 | 잡힘(가짜 어댑터 브라우저) | `web/e2e/apply.spec.ts` 묶음에서 1건 실패 |
| W15 | `web/src/screens/inspection/LineReview.tsx:94` | 라인 재검의 합격이 첫 누름에 기록 | **살아남음**(형·단위·가짜·실제 백엔드) → 13차: 잡힘(실제 백엔드 `line-review.spec.ts`) | 실제 백엔드 시험은 라인 재검 화면을 열지 않습니다. 팀 서버 시험 `web/e2e-team/line-review.spec.ts:147-156`이 두 번 누르기를 확인하지만 이 조사에서는 돌리지 않았습니다(m-04) |
| W16 | `web/src/screens/operation/DesignateDialog.tsx:186` | 고정 평가셋 비교가 필요한데 지정 단추가 켜짐 | **살아남음**(모든 층) → 13차: 잡힘(실제 백엔드 `designate-field-comparison.spec.ts`) | 어느 시험도 이 상태를 만들지 않습니다(가짜 어댑터는 `fieldComparisonRequired: false` 고정). 서버가 409 `field_comparison_required`로 거절하며 `backend/tests/test_v2_field_learning.py:225`가 확인합니다(m-05) |
| W17 | `web/src/screens/operation/CriterionEditor.tsx:265` | 자동 합격 중지·영역 보류 중에 최소 불량 수 낮추기·예외 허용을 저장할 수 있음 | **살아남음**(형·단위·가짜·실제 백엔드 `region.spec.ts`) → 13차: 잡힘(실제 백엔드 `criterion-restriction.spec.ts`) | `region.spec.ts`의 "저장 비활성" 단언은 다른 조건으로도 비활성이라 이 조건을 가려내지 못합니다. 서버는 중지 중과 영역 보류 중의 예외 허용·최소 불량 수 낮추기를 모두 409 `limitation_changed`로 거절하므로(`backend/api/v2/inspection_region.py:429` `check_approval`: 중지는 `field_evidence.check_release`, 영역 보류는 `pass_context().regionHold`; 앞쪽은 서버 변이 R11로 확인) 화면의 고장만으로는 기준이 풀리지 않습니다(m-06) |
| W18 | `web/src/domain/fieldNotice.ts:88` | 기한이 지난 표본 확인 알림을 보이지 않음 | 잡힘(단위) | `fieldNotice.test.ts` › 삭제한 검사에는 사진 링크를 만들지 않고 기한 초과 알림을 유지합니다 |
| W19 | `web/src/domain/drift.ts:125` | 하루가 한도를 넘어도 '범위 안'으로 표시 | 잡힘(단위) | `drift.test.ts` › 재검률은 장수로 묶고, 하루라도 넘으면 벗어남입니다 |
| W20 | `web/src/domain/drift.ts:241` | 측정값을 한도로 반올림(2.04%가 한도 2%로 읽힘) | 잡힘(단위) | `drift.test.ts` › 적은 양을 0으로, 전체 미만을 100%로 반올림하지 않고 설정과 측정을 구분합니다 |
| W21 | `web/src/domain/reviewOpinion.ts:35` | 무작위 표본 사진에서 모델 판정을 재검자에게 보임 | 잡힘(단위) | `reviewOpinion.test.ts` › 이상 점수가 두 경계 사이이면 불량이라고 단언하지 않으며 합격은 재확인한다 |

W04, W07, W08, W13, W14, W15, W21의 첫 형태(`false && …`)는 엄격한 형 검사(TS7027 도달 불가 코드, 좁히기 오류)에 걸려 무효였고, 같은 고장을 형을 지키는 식으로 다시 써서 돌린 결과가 위 표입니다. W17의 실제 백엔드 첫 실행은 `criterion-change.spec.ts`의 설정 단계에서 백엔드 연결이 끊겨(`fetch failed`) 실패했는데, 이는 변이와 무관한 기반 문제이므로 잡힘으로 세지 않고 `region.spec.ts`만으로 다시 돌렸습니다.

웹 변이를 죽이는 시험은 추가하지 않았습니다. W15는 이미 팀 서버 시험이 덮고 있고, W16·W17은 서버가 결과를 지키므로 "불량이 합격하거나 놓친 불량이 가려지는" 변이가 아닙니다. 세 경우 모두 라인 재검·지정 창·기준 편집 창을 정적 마크업으로는 그릴 수 없어(Radix 대화 상자는 포털에 그려지고 단위 시험에는 DOM이 없습니다) 실제 백엔드에서 해당 상태를 만드는 브라우저 시나리오가 필요합니다. 13차에서 이 세 시나리오를 추가했습니다("후속 작업 (13차)" 절).

## 아무것도 확인하지 않는 시험, 실제 서버를 꾸민 응답으로 바꾸는 시험, 실패할 수 없는 단언

### 아무것도 확인하지 않거나 무엇이든 통과시키는 시험

백엔드 시험 함수 전체를 구문 트리로 훑어 `assert`·`pytest.raises`·확인용 도우미 호출이 없는 함수를 찾았습니다. 안전 모듈의 시험에는 없었습니다.

| 위치 | 내용 |
|---|---|
| `backend/tests/test_automl_trainer.py:228` `test_edge_case_short_epochs` | 학습률 스케줄러를 두 번 진행시키기만 하고 값을 확인하지 않습니다. 예외가 없으면 통과합니다. |
| `backend/tests/test_device.py:138` `test_clear_device_cache` | 캐시 비우기를 부르기만 합니다. 예외가 없으면 통과합니다. |
| `backend/tests/test_sqlite_schema.py:208` | 단언이 없지만 고치기 전에는 예외가 났다는 회귀 시험이라 의미가 있습니다(참고). |
| `backend/tests/test_inspection_tiles.py:108, 141`, `backend/tests/test_patch_classification.py:289, 371` | 단언이 별도 프로세스 스크립트 안에 있고 `check=True`로 실패를 전합니다. 의미는 있으나 `MODU_ANOMALY_PYTHON`이 없으면 건너뜁니다(참고). |
| `backend/tests/test_api_v2.py:213` | `body["verdict"] in {"OK","NG","REVIEW"}` — 단일 사진 판정이 어떤 값이어도 통과합니다. 보류 중인 모델의 합격이 재검으로 바뀌는지는 이 시험이 보지 않습니다. |
| `backend/tests/test_api_v2_detection.py:102` | `judged["verdict"] in ("OK","NG","REVIEW")` — 위와 같습니다. |
| `backend/tests/test_operating_model.py:429` | `status_code in (200, 202)` — 바로 다음 줄이 `trial is True`를 확인하므로 실질 위험은 작습니다(참고). |

웹은 `test(...)`/`it(...)` 본문에 `expect`나 확인 도우미가 없는 경우를 찾았습니다. 기본 실행에 들어가는 시험에는 없었고, 걸린 것은 환경 변수(`MV_SHOTS`, `MV_MEASURE`, `MV_LABEL_TIMING`)가 있을 때만 도는 화면 캡처·측정 스크립트(`web/e2e/manual-capture*.spec.ts`, `web/e2e/round2-*.spec.ts`, `web/e2e-http/label-timing.spec.ts`)뿐입니다.

### 실패할 수 없는 단언

`not.toContainText('…')`의 문구가 제품 코드(웹·백엔드)와 그 시험 파일 어디에도 없으면, 화면에 그 문구가 나올 길이 없어 단언이 실패할 수 없습니다. 후보 55줄 중 대부분은 숫자·파일명·합성 문구의 서식 회귀(`'0.1 GB'`, `'합격 0%'`, `'9,007,199,254,740,992장'` 등)라 다시 나빠지면 실패할 수 있으므로 제외했고, 안전과 관련된 고정 문장 6줄을 하나씩 확인했습니다.

| 위치 | 단언 | 문제 |
|---|---|---|
| `web/e2e/field-evidence.spec.ts:135` | `not.toContainText('양품으로 보았습니다')` | 무작위 표본에서 모델 판정을 감추는지 보는 단언인데, 제품의 실제 문장은 "모델은 합격으로 보았습니다"(`web/src/messages.routing.ts:22`)와 "양품 · 확신도 …"입니다. 감춤이 깨져도 이 줄은 실패하지 않습니다(같은 동작은 단위 시험이 잡습니다, W21). |
| `web/e2e-http/operation-review-order.spec.ts:93`, `:118` | `not.toContainText('재검을 확정하면')` | 제품에 없는 문장입니다. |
| `web/e2e-http/journey.spec.ts:1140` | `not.toContainText('모두 재검 또는 불합격으로 보내는 기준')` | 제품에 없는 문장입니다. |
| `web/e2e-http/evaluation-figures.spec.ts:268` | `not.toContainText('놓친 불량 위치')` | 제품에 없는 문구입니다(놓친 위치 표시가 나와도 다른 낱말로 나옵니다). |
| `web/e2e-http/apply.spec.ts:355` | `not.toContainText('폴더 검사의 한 장씩 확인')` | 제품에 없는 문장입니다. |

### 실제 백엔드 시험 안에서 서버 응답을 꾸미는 시험

`web/e2e-http`(실제 백엔드를 띄우는 묶음)에는 `route.fulfill(...)`이 182곳 있습니다. 어림 분류로 실제 응답을 받아 고쳐 돌려주는 곳 82, 처음부터 만든 JSON 48, 오류 상태 주입 47, 기타 5이며, 이와 별도로 연결 끊기(`route.abort`) 103곳이 있습니다. 오류·연결 끊기 주입은 실패 처리를 보는 정상적인 쓰임입니다. 문제는 안전 상태를 서버가 실제로 만들 수 있는지 확인하지 않은 채 화면만 시험하는 아래 경우입니다. 이 시험들은 서버가 그 조합을 내지 못하거나 다른 모양으로 내도 계속 통과합니다.

| 위치 | 꾸민 내용 |
|---|---|
| `web/e2e-http/operation-reentry.spec.ts:93, 99, 131, 160` | 재지정 뒤 재진입 근거(`reentryEvidence.missed=1`, `missRateUpper95=1`)와 현장 근거(`missed=9`, `approximateUnits`)를 바꾸고, 검사 목록을 재검 4장짜리 하나로 바꿉니다. |
| `web/e2e-http/operation-samples.spec.ts:110, 127` | 검사 목록을 비우고 현장 근거의 표본 기한(`pendingDeadline`)을 지웁니다. |
| `web/e2e-http/operation.spec.ts:362, 367` | 자동 불합격 중지(`activeRejectStop`)를 주입하고 불합격 안전 항목을 통째로 만듭니다. |
| `web/e2e-http/criterion-change.spec.ts:611` | 운영 현황에서 `passCriterionRevision`을 지웁니다(같은 파일 446은 역할을 읽기 전용으로 바꾸는 권한 시험이라 제외). |
| `web/e2e-http/setting-criteria.spec.ts:26` | 저장된 표본 확인 기준을 잘못된 값(`goodOnlyStartingMode: 'invalid'`)으로 바꿉니다. |
| `web/e2e-http/trends.spec.ts` (고친 응답 12, 만든 응답 3), `web/e2e-http/operations-retry.spec.ts` (7, 7), `web/e2e-http/line-keys.spec.ts` (6, 2), `web/e2e-http/status-reads.spec.ts` (5, 1) | 추이 수치, 재시도 상태, 라인 키 목록, 상태 조회를 바꿉니다. 대부분 표시 시험입니다. |
| 관리·백업·저장 공간·대기열 시험(`admin-setup`, `admin-recovery`, `backup-status`, `storage-admin`, `storage-refusal`, `queue-recovery`, `folders`, `input-upgrade`) | 판정과 무관한 운영 화면의 상태를 꾸밉니다. |

권장: 판정·근거 상태를 꾸미는 위 다섯 파일은 서버가 같은 상태를 실제로 만드는 백엔드 시험(예: `backend/tests/test_field_evidence.py`, `backend/tests/test_operations_stage2.py`)의 응답 사본을 고정 자료로 쓰거나, 꾸민 필드마다 "서버가 이 조합을 낸다"는 백엔드 시험을 짝지어 두는 편이 안전합니다.

## 확인했고 문제가 없던 것

- **제품 결함(blocker)은 찾지 못했습니다.** 살아남은 변이를 하나씩 읽으며 지금 코드에서 불량이 합격하는 경로가 있는지 확인했고, 찾은 것은 모두 "한 줄이 망가져도 시험이 모르는" 시험 공백이었습니다.
- **다른 방어가 겹쳐 결과가 같은 변이(시험을 더하지 않음).** 13차에서는 아래 두 묶음의 F18, I03, P01, RC05, F35, D22, T04에도 이를 잡는 시험을 더했고(부록 C), F33은 동등 변이로 다시 나눴습니다. 라인의 재진입 보류는 그대로입니다. 아래 설명은 이전 차수의 판단입니다.
  - F18 (`backend/api/v2/field_evidence.py:482`): 배정 기록의 `automaticPass`를 잘못 써도 호출부(`backend/api/v2/inspection.py:720`, `backend/api/v2/line_inference.py:292`)가 최종 판정으로 다시 계산합니다.
  - F33 (`backend/api/v2/field_evidence.py:284`): 양품만 쓰는 시작 방식에서 놓침이 관찰되면 `stop_reason`이 따로 중지합니다.
  - I03 (`backend/api/v2/inspection.py:680`): 지정되지 않은 모델의 합격은 같은 반복 안의 지정 교차 분기(`backend/api/v2/inspection.py:704`)와 겹쳐 재검이 됩니다.
  - P01 (`backend/api/v2/photo_format.py:33`): 16비트 회색조를 모드로 거르지 않아도 TIFF는 비트 깊이 태그 검사, PNG는 타일 검사가 같은 사진을 `unsupported_depth`로 거절합니다(변이를 넣고 두 형식을 직접 열어 확인, Pillow 12.3).
  - RC05 (`backend/api/v2/review_claims.py:111`): 두 번째 의견의 키(`second/inspection/{검사}-{사진}/{판}`)에 사진 번호가 이미 들어 있어, 다른 사진의 의견은 키 비교에서 걸립니다.
  - 라인의 재진입 보류(LI04 중 재진입 부분): 정책을 만들 때 재진입이면 자동 합격 중지로 표시되어(`backend/api/v2/inspection.py` `policy_view`) 채점 단계에서 먼저 보류됩니다. LI04 시험은 이 때문에 재진입이 아니라 점수 유효성 경로로 썼습니다.
- **불합격·재검 쪽으로만 바뀌는 변이(안전 방향).**
  - F35 (`backend/api/v2/field_evidence.py:471`): 합격 후보를 불합격 흐름에 넣으면 `route`가 사람에게 보내거나 불합격으로 둡니다.
  - D22 (`backend/api/v2/designation.py:348`): 음수 놓침을 받아도 `pass_criterion`이 `missed == 0`을 요구하므로 보류됩니다.
  - T04 (`backend/api/v2/routes.py:2891`): 상자 수 한도에 걸린 결과에서 보류를 빼도, 상자를 점수 내림차순으로 자르고(`backend/engine/getitune_portable.py`) 남은 상자는 모두 바닥값 이상이라 판정은 재검 또는 불합격입니다.
- **동등 변이.** V12 (`backend/api/v2/verdict.py:128`): 고른 기준값은 정의상 놓친 불량을 남기지 않으므로 바꾼 식과 원래 식의 결과가 같습니다.
- **웹의 안전 상태는 서버가 다시 지킵니다.** W16의 고정 평가셋 비교 요구는 409 `field_comparison_required`(`backend/tests/test_v2_field_learning.py:225`), W17의 중지·영역 보류 중 기준 완화는 409 `limitation_changed`(서버 변이 R11과 새 시험으로 확인)로 거절됩니다.
- **잠금·판 번호·배정 확인.** 잠금을 건너뛰거나 판 번호·검토 배정을 무시하는 변이 12개 가운데 9개(D18, I12, I15, I18, DR05, K09, LI12, RC06, RC07)는 기존 시험이 잡았습니다. 남은 셋 가운데 D14(지정 미리 보기 중 변경)와 R01(판정 기준을 바꾸기 전의 예외)은 새 시험으로 잡았고, LI13(라인 재검 배정)은 판 번호 비교가 덮어쓰기를 막으므로 minor로 남겼습니다(m-01). 13차에서 LI13도 새 시험으로 잡았습니다.

## 확인하지 않은 것

- **팀 서버 브라우저 시험(`web/e2e-team`).** 설치한 HTTPS 팀 서버가 필요해 돌리지 않았습니다. 라인 재검 화면의 두 번 누르기(W15)는 이 묶음만 확인합니다. 13차에서는 이 묶음을 임시 팀 서버로 돌렸습니다(실행 기록 참고).
- **실제 백엔드 브라우저 시험의 대부분.** 웹 변이 가운데 단위·가짜 어댑터 시험에서 살아남은 W17만 `region.spec.ts`로 돌렸습니다. W15·W16은 해당 상태를 만드는 시험이 없다는 것을 코드 검색으로 확인했고 돌리지 않았습니다. 13차에서는 바꾸거나 새로 쓴 실제 백엔드 시험 파일을 모두 돌렸습니다.
- **엔진 쪽 코드.** `backend/engine`(학습, 추론, 박스 해석, 이상 점수 계산, ONNX 실행)에는 변이를 넣지 않았습니다. 이번 대상은 서버의 판정·근거·관문 모듈입니다.
- **전체 백엔드 시험으로 모든 변이 판정.** 변이마다 전체 시험(8조각, 한 번에 10분 이상, 이번 부하에서는 85분)을 돌리지는 않았습니다. 대신 대상 줄을 실행하는 시험만 골랐고, 살아남은 변이는 백엔드 시험 전체(564개 파일 중 557개)의 줄 기록으로 다시 골랐습니다. 별도 프로세스(학습 CLI, 패키지 실행, 하위 서버) 안에서만 실행되는 줄은 줄 기록에 잡히지 않으므로, 그런 경로로만 검증되는 결함은 "살아남음"으로 과대 집계되었을 수 있습니다. 어떤 시험도 그 줄을 실행하지 않은 경우는 부록 A에 "줄 기록 밖"으로 표시했습니다.
- **줄 기록에서 빠진 시험.** 하위 프로세스를 죽이고 다시 띄우는 수용 시험 6개 파일은 줄 기록을 켜면 50분 제한을 넘겨 (3)의 선택에 들어가지 않았고, 줄 기록 중 실패한 기존 시험 6개(`test_service_s1_01.py` 4개, `test_service_s6_01.py` 1개, `test_source_ci_model_lanes.py` 1개)도 빠졌습니다(서버 체크아웃에 저장소 최상위 `node_modules`가 없던 탓으로, 설치한 뒤 다시 돌려 모두 통과). P01은 (3)에서 고른 시험 303개가 30분 안에 끝나지 않아 전체 시험 결과가 없습니다.
- **동시성.** 잠금을 건너뛰는 변이(I18 등)는 단일 요청 시험으로만 판정했습니다. 경합을 일부러 만드는 시험은 따로 쓰지 않았습니다(D14는 미리 보기 중의 변경을 끼워 넣어 재현).
- **다른 화면·기능.** 보고서 PDF, 알림 메일·웹훅, 백업·복원, 라벨 작업, 데스크톱 앱, 도우미는 대상이 아니었습니다.
- **기존 결함 목록 대조.** 지침대로 모든 결과를 낸 뒤에만 `docs/rebuild/polish-ledger-*.md`와 `docs/rebuild/review-*.md`를 읽어, 이미 알려진 항목을 발견 사항 표의 "이미 알려짐" 칸에 표시했습니다.

## 후속 작업 (13차)

2026년 12월 17일 · 기준 브랜치 `rebuild/web-simple`(병합 커밋 `ad8ae0fcf`)을 받은 뒤 같은 브랜치에서 이어서 작업했습니다. 이번에도 제품 코드는 바꾸지 않았고 시험과 시험 고정 자료만 고쳤습니다. 새 시험이 드러낸 제품 결함은 없어 `xfail(strict=True)`로 표시한 시험도 없습니다.

### 처리 결과

| 항목 | 처리 | 확인 |
|---|---|---|
| m-01 (LI13) | `test_a_line_recheck_claimed_while_a_confirmation_waits_cannot_be_confirmed_over_the_claimant`를 추가했습니다. 접근 확인을 통과한 뒤, 잠금 안의 재확인 직전에 다른 검토자가 사진을 맡은 상태를 만들면 관리자의 확정은 409 `claimed`로 거절되고, 맡은 사람은 불합격으로 확정할 수 있습니다. 접근 확인도 맡은 사진을 거절하므로, 두 확인 사이에 배정이 바뀌는 경우만 이 줄을 가려냅니다. | 변이 LI13을 잡음 |
| m-02 (K06) | `test_calibration_for_a_model_that_is_not_operating_is_never_ready_to_apply`: 운영 모델이 아닌 모델의 보정 미리 보기는 `not_designated`이고 적용 준비가 되지 않으며 제안 값이 없습니다. 운영 모델은 같은 자료로 적용 준비가 됩니다. | K06을 잡음 |
| m-03 (DR09) | `test_drift_alerts_are_sent_only_for_the_operating_model`: 운영 모델이 바뀐 뒤 이전 모델에는 변화 감지 경보를 넣지 않고 운영 모델에만 넣습니다. | DR09를 잡음 |
| m-04 (W15) | 실제 백엔드 시나리오 `web/e2e-http/line-review.spec.ts`와 고정 자료 `line_review_fixture.py`를 추가했습니다. 합격 첫 누름에는 확정 요청을 보내지 않고 서버의 판정도 재검으로 남으며, 두 번째 누름에만 합격이 기록됩니다. 불합격은 한 번에 기록됩니다. | 변이 W15를 잡음 |
| m-05 (W16) | `web/e2e-http/designate-field-comparison.spec.ts`: 운영 모델로 검사한 현장 사진을 이름표 후보로 보내 불량 이름표를 붙인 뒤 다시 학습하면, 서버의 지정 미리 보기가 고정 평가 사진 비교를 요구합니다. 지정 창은 안내를 보이고 사유 입력과 지정 단추를 막습니다. 서버도 409 `field_comparison_required`로 거절하고 운영 모델은 그대로입니다. | W16을 잡음 |
| m-06 (W17) | `web/e2e-http/criterion-restriction.spec.ts`: 검사 영역을 바꿔 자동 합격이 보류된 동안, 사유까지 적고 최소 불량 사진 수를 낮추면 저장이 막힙니다. 엔터로 제출해도 확인 창이 열리지 않고 요청도 나가지 않습니다. 같은 칸에 더 큰 수를 적으면 저장됩니다. 서버도 같은 완화를 409 `limitation_changed`로 거절합니다. 영역을 바꾸면 서버가 저장된 예외를 해제하므로, `restricted && allow`(보류 중 예외 유지) 조건만 따로 가려내는 상태는 실제 서버에서 현장 운영 중지로만 생깁니다. 그 조건만 따로 보는 실제 백엔드 시험은 없습니다(남은 것 참고). | W17을 잡음 |
| m-07 | 실패할 수 없던 단언 6줄을 제품이 실제로 쓰는 문장으로 바꿨습니다(아래 표). | 웹 변이 W21(무작위 표본에서 모델 판정을 보임)을 이제 가짜 어댑터 시험 `web/e2e/field-evidence.spec.ts`도 잡습니다. 이전에는 단위 시험만 잡았습니다. |
| m-08 | 실제 백엔드 묶음의 꾸민 응답을 서버가 만든 상태로 바꿨습니다(아래 표). 서버가 만들 수 없는 응답 모양만 실제 응답을 고쳐 남겼고, 그 이유를 시험 주석에 적었습니다. | 해당 시험 통과(실행 기록) |
| m-09 | `backend/tests/test_api_v2.py::test_journey_predict_one_new_photo`: 방금 학습한 모델은 현장 근거가 없으므로 정상 예측이면 재검, 불량 예측이면 불합격 또는 재검입니다. `backend/tests/test_api_v2_detection.py`: 박스가 없으면 (`REVIEW`, `unverified_empty_detection`), 박스가 있으면 불합격 또는 재검입니다. 두 시험 모두 합격이 나오면 실패합니다. | 백엔드 전체 시험에서 통과 |
| m-10 | `test_automl_trainer.py::test_edge_case_short_epochs`: 예열 1회와 학습률 [1e-3, 1e-3, 1e-6]을 확인합니다. `test_device.py::test_clear_device_cache`: CPU는 메모리 정리만, `cuda`는 정리 뒤 캐시 비우기를 부르는지 확인합니다. 참고로 적은 `test_operating_model.py`의 `status_code in (200, 202)`는 경로가 정한 `== 202`로 고쳤습니다. | 통과 |
| m-11 | `backend/conftest.py`에 `pytest_runtest_teardown`(trylast)을 두어, 매 시험 정리 단계에서 처리 시간 측정 작업(`model_timing._background`)의 대기열이 빌 때까지 기다립니다. | 두 모델을 학습하는 `test_designation_refuses_when_the_operating_model_changes_during_its_preview` 바로 뒤에, `routes._predict`를 바꾸고 30초 기다리는 임시 시험을 순서 고정으로 두었습니다. 정리 단계가 있으면 바꾼 함수가 불린 횟수가 0번, 정리 단계를 빼면 두 번 모두 16번이었습니다. 임시 시험은 지웠습니다. |

### 기존 시험이 놓친 변이 67개

이전 차수의 새 시험 51개가 55개를 잡고, 이번에 추가한 시험 10개가 10개(LI13, K06, DR09, F18, F35, D22, T04, RC05, P01, I03)를 잡습니다. 이전에 "다른 방어·안전 방향"으로 둔 F18, F35, D22, T04, RC05, P01, I03은 지금 불량이 합격하지는 않지만, 그 줄이 망가지면 겹친 방어 한 겹에만 기대게 됩니다. 그래서 불량이 합격하는 쪽으로 이어질 수 있는 경로로 보고 시험을 더했습니다. 남은 두 개(V12, F33)는 동등 변이라 어떤 시험으로도 잡을 수 없습니다. F33은 관찰된 놓침이 있으면 `stop_reason`이 중지하거나, 상한이 목표 이하일 때만 풀립니다. 그때는 `verified`도 참이므로 바꾼 식과 원래 식의 최종 사유가 같습니다.

**최종: 67개 중 잡힘 65개, 살아남음 2개(동등).** 전체로는 209개 중 207개를 잡습니다(기존 시험 142개, 새 시험 65개). 변이별로 잡은 시험은 부록 C에 있습니다.

모듈별로 다시 세면 다음과 같습니다("새 시험으로 잡음"은 이전 차수와 이번 차수를 합친 수).

| 모듈 | 변이 | 기존 시험이 잡음 | 새 시험으로 잡음 | 동등 | 남음 |
|---|---:|---:|---:|---:|---:|
| `anomaly.py` | 2 | 2 | 0 | 0 | 0 |
| `calibration.py` | 12 | 9 | 3 | 0 | 0 |
| `classification_gate.py` | 9 | 6 | 3 | 0 | 0 |
| `designation.py` | 24 | 17 | 7 | 0 | 0 |
| `drift.py` | 10 | 4 | 6 | 0 | 0 |
| `field_evidence.py` | 35 | 23 | 11 | 1 | 0 |
| `inspection.py` | 22 | 15 | 7 | 0 | 0 |
| `inspection_evidence.py` | 12 | 8 | 4 | 0 | 0 |
| `inspection_region.py` | 15 | 10 | 5 | 0 | 0 |
| `legacy_inputs.py` | 4 | 3 | 1 | 0 | 0 |
| `line_inference.py` | 17 | 9 | 8 | 0 | 0 |
| `localization_gate.py` | 4 | 4 | 0 | 0 | 0 |
| `original_input.py` | 3 | 3 | 0 | 0 | 0 |
| `photo_format.py` | 6 | 3 | 3 | 0 | 0 |
| `review_claims.py` | 7 | 6 | 1 | 0 | 0 |
| `routes.py` | 6 | 3 | 3 | 0 | 0 |
| `sequential_gate.py` | 4 | 3 | 1 | 0 | 0 |
| `verdict.py` | 17 | 14 | 2 | 1 | 0 |
| 합계 | 209 | 142 | 65 | 2 | 0 |

서버에서 순서를 고정하고(`-p no:randomly`), 변이마다 그 변이를 위해 쓴 시험만 돌려 다시 확인했습니다. 먼저 변이 없이 새 시험 61개가 모두 통과했습니다(61 passed). 이어서 70개 변이(위 65개와, 기존 시험도 잡는 A01·A02·S03·DR06·V07)마다 해당 시험이 실패했습니다. 끝난 뒤 사본의 대상 파일이 원래 바이트와 같음을 확인했습니다(`dirty=[]`).

### 실패할 수 없던 단언을 바꾼 결과 (m-07)

| 위치 | 이전 | 이번 |
|---|---|---|
| `web/e2e/field-evidence.spec.ts` | `not.toContainText('양품으로 보았습니다')` | 표본 사진에 "표본 확인 사진이므로 모델 판단을 보이지 않습니다."가 보여야 합니다. "모델은 합격으로 보았습니다"와 `(양품\|불량) · 확신도` 형식의 모델 의견은 없어야 합니다. |
| `web/e2e-http/operation-review-order.spec.ts` 두 곳 | `not.toContainText('재검을 확정하면')` | 삭제한 검사의 재검 안내 전체 문장("… 해당 검사에서 사진을 열거나 판정을 확정할 수 없습니다.")이 운영 추이와 추이 화면의 주의 문구에 있어야 합니다. |
| `web/e2e-http/journey.spec.ts` | `not.toContainText('모두 재검 또는 불합격으로 보내는 기준')` | 결과 제목 영역에 점수만 비교한 선별 결과 문장("저장한 판정 기준과 별도로 점수만 비교한 결과입니다.")이 없어야 합니다. 이 문장은 아래 접힌 숫자 영역에만 나옵니다. |
| `web/e2e-http/evaluation-figures.spec.ts` | `not.toContainText('놓친 불량 위치')` | 위치를 찾지 못한 불량 수를 잰 평가에는 "이 평가에는 위치를 찾지 못한 불량 사진 수가 없습니다."가 없어야 합니다. |
| `web/e2e-http/apply.spec.ts` | `not.toContainText('폴더 검사의 한 장씩 확인')` (지운 옛 문구) | 재검 묶음이 있으면 지금 안내("사진을 확대해 정답 영역과 모델이 찾은 영역을 비교하십시오.")가 있어야 하고, 없으면 묶음이 그려지지 않아야 합니다. |

### 실제 백엔드 묶음에서 꾸민 응답을 바꾼 결과 (m-08)

| 위치(이전) | 꾸민 내용 | 이번 |
|---|---|---|
| `operation-reentry.spec.ts:93` | 재지정 근거 `missed=1`, `missRateUpper95=1`, 현장 근거 `missed=9`, `approximateUnits` | 실제 기록으로 바꿨습니다. `web/e2e-http/reentry_fixture.py`가 서버의 현장 배정(`field_evidence.assign`, 운영 모델의 실제 검사 정책)으로 재지정 뒤 사진 4장을 기록하고 사람이 확인합니다. 서버가 잡은 불량 2, 놓친 불량 1, 양품 1을 셉니다. 시험은 이 값을 API로 확인한 뒤 화면을 봅니다. 현장 근거를 꾸미던 부분은 없앴습니다. 서버는 도착 순서로 앞선 확인이 모두 끝난 묶음까지만 잡은 불량과 양품으로 셉니다. 놓친 불량은 바로 셉니다. 그래서 첫 실행에서 확인하지 않은 실제 검사를 먼저 돌렸을 때는 잡은 불량 0, 양품 0, 놓친 불량 1이었습니다. 확인한 기록을 먼저 남기도록 순서를 바꿨습니다. |
| `:99` | 검사 목록을 재검 4장짜리 하나로 바꿈 | 다시 지정한 모델로 실제 검사 2장을 돌리고, 서버의 `reviewCount`로 할 일의 재검 수를 단언합니다. |
| `:131` | 역할을 열람자·검사자로 바꿈 | 남겼습니다. 단일 사용자 서버는 역할을 내지 않으므로(역할은 팀 서버에서만 생깁니다) 실제 응답의 접근 정보만 바꿉니다. 이 단계는 이제 실제 기록을 넣기 전에 돌며, 그때 서버는 놓칠 수 있는 비율을 실제로 계산할 수 없다고 보냅니다. |
| `:160` | 재지정 근거 세 조합 | 첫 조합(놓친 불량 있음)은 위 실제 기록으로 바꿨고, "불량 N묶음을 더" 문구가 어떤 수로도 나오지 않음을 단언합니다. 확인 수를 읽지 못한 기록(`missed: null`)과 놓침 없이 필요한 불량을 다 채운 경계값은 서버가 보내지 않는 응답 모양입니다. 그래서 실제 응답의 재지정 근거만 바꿔 남겼습니다. |
| `operation-samples.spec.ts:110` | 검사 목록을 비움 | 실제로 검사를 보관하고 삭제를 요청합니다. 확인하지 않은 표본이 남은 검사는 서버가 409 `inspection_evidence_pending`으로 삭제를 거절합니다(`backend/tests/test_day_one_routing.py::test_delete_preserves_pending_field_reviews_until_last_agreement`와 같은 동작). 뽑힌 표본의 수와 기한도 그대로입니다. 시험은 이를 API로 확인한 뒤, 할 일이 보관한 검사의 재검 8장과 "보관한 검사의 현장 확인이 남아 있습니다."를 보이는지 봅니다. 보관한 검사도 기본 목록에 남으므로, 검사 목록에 재검이 없는데 표본만 남은 상태는 이 경로로 만들 수 없습니다. 그 안내("검사 목록에 남은 재검은 없습니다."와 결정 기록 링크)는 실제 목록 응답에서 검사만 빼서 남겼습니다. 이 단계는 시험 끝으로 옮겼습니다. |
| `:127` | 표본 기한을 지움 | 남겼습니다. 표본이 남아 있으면 서버는 늘 기한을 보내므로(배정 기한이 없으면 배정 시각 + 24시간) 이전 서버의 응답으로 표시했습니다. |
| `operation.spec.ts:362, 367` | 자동 불합격 중지를 주입하고 불합격 안전 목록을 통째로 만듦 | 새 `web/e2e-http/reject-stop.spec.ts`로 옮겼습니다. `reject_stop_fixture.py`가 저장된 모델이 있는 새 프로젝트에서 서버의 현장 배정으로 불합격 표본 4장을 만들고, 사람이 모두 양품으로 확인합니다. 그러면 서버가 두 번째 확인에서 스스로 자동 불합격을 멈춥니다(중지 당시 2장 중 2장, 현재 4장 중 4장). 운영 모델이 아닌 모델의 근거 없는 중지와, 이전 설치가 남긴 근거 없는 중지(`--legacy`)는 기존 `calibration_fixture.py`의 `pause`처럼 저장소에 직접 씁니다. 운영 현황과 중지 목록이 서로 다른 중지를 가리키는 경우는 서버 하나로 만들 수 없습니다. 그래서 실제 운영 현황 응답의 중지 시각이나 모델만 바꿔 남겼습니다. 이전 시험은 운영 현황이 다른 모델을 가리키면 중지 당시 수가 사라진다고 단언했습니다. 하지만 실제 중지 목록은 운영 모델의 중지에 당시 수(`samplesAtStop`)를 함께 보내고, 화면은 그 수를 운영 모델에만 붙입니다. 꾸민 목록에는 이 값이 없어서 이전 단언이 통과했던 것이므로, 단언을 실제 동작에 맞췄습니다. 같은 모델의 다른 중지 시각을 가리키는 경우에는 지금도 당시 수를 보이지 않습니다. `operation.spec.ts`의 첫 시험에서는 이 부분을 뺐습니다. |
| `criterion-change.spec.ts:611` | 기준 판 번호를 지움 | 남겼습니다. 시험 이름이 말하는 "운영 기준을 대조할 수 없는 서버", 즉 이전 서버의 응답입니다. 지금 서버는 64자리 판 번호를 보낸다는 단언을 앞에 추가했습니다. |
| `setting-criteria.spec.ts:26` | 잘못된 시작 방식 | 남겼습니다. 서버는 잘못된 값을 보내지 않으므로 화면의 방어를 보는 시험입니다. 서버가 잘못된 시작 방식 저장을 422로 거절하고 저장값이 그대로라는 단언을 추가했습니다. |

`trends`, `operations-retry`, `line-keys`, `status-reads`와 관리·백업 화면의 꾸민 응답(이전 표의 아래 두 줄)은 판정·근거 상태가 아니어서 이번 범위에 넣지 않았습니다.

### 실행 기록

- **커밋.** `28b2e8d40`에 백엔드 시험 10개, `00418d604`에 약한 백엔드 단언 수정과 학습 뒤 처리 시간 측정 정리가 있습니다. 실제 백엔드 브라우저 시험, 고정 자료, 이 보고서는 그다음 커밋에 있습니다. 제품 코드는 바꾸지 않았습니다.
- **백엔드 전체 시험.** 개발 서버의 별도 작업 사본에서 저장소 최상위 `npm ci`를 먼저 하고, `00418d604`에서 `scripts/rebuild/run_backend_tests.sh`(8조각, 4,706초)를 돌렸습니다. 이후 커밋은 웹 시험과 문서만 바꿉니다. 결과는 **9,144개 통과, 64개 건너뜀, 2개 실패**입니다. 새 시험 61개는 모두 통과했습니다.
  - 실패 1: `backend/tests/test_service_s3_01.py::test_a_read_error_at_the_header_probe_is_not_remembered`. 첫 썸네일 요청이 400이 아니라 200이었습니다. 이 시험은 프로세스 전체의 `open`을 바꿔 그 파일의 첫 열기만 실패시키므로, 앞서 돈 시험에 따라 결과가 바뀔 수 있습니다. 단독으로 두 사본에서 3번씩, 파일 전체(41개)를 순서 시드 1·7·42와 순서 고정으로 다시 돌려 모두 통과했습니다. 원인은 더 조사하지 않았습니다.
  - 실패 2: `backend/tests/test_local_host_client.py::test_lost_or_malformed_helper_revokes_readiness_and_fails_closed[print('not a frame',flush=True);time.sleep(10)]`. 도우미가 준비 신호 0.05초 뒤 잘못된 출력을 내는 시험인데, `start()`가 준비 전에 종료로 판단했습니다(`Local helper exited during startup`). 시간에 민감한 시험이며, 파일 전체(7개)를 3번 다시 돌려 모두 통과했습니다.
  - 이 브랜치는 두 시험이 지나는 경로(데이터셋 썸네일, 로컬 도우미)를 바꾸지 않았습니다.
- **웹 형 검사·린트·단위 시험.** 저장소 최상위 `npm ci`와 형 검사 rc=0, `web` 형 검사 rc=0, 린트(`eslint --max-warnings 0`과 `prettier --check`) rc=0, vitest **192개 파일, 1,882개 통과**. 실제 백엔드 시험을 고친 뒤 형 검사와 린트를 다시 돌려 둘 다 rc=0이었습니다.
- **가짜 어댑터 브라우저 시험.** 바꾼 `web/e2e/field-evidence.spec.ts`만 돌려 **5개 통과**.
- **실제 백엔드 브라우저 시험(`web/e2e-http`).** 이번에 바꾸거나 새로 쓴 13개 파일(69개 시험)을 돌렸습니다. 첫 실행은 **64개 통과, 5개 실패**였습니다. 실패한 시험과 원인은 다음과 같습니다.
  - `line-review.spec.ts`: 단추 이름 "합격으로 확정"이 "불합격으로 확정"에도 맞았습니다. 정확히 일치하도록 고쳤습니다.
  - `operation-reentry.spec.ts`: 서버의 도착 순서 집계 규칙 때문입니다(m-08 표).
  - `operation-samples.spec.ts`: 서버가 표본이 남은 검사의 삭제를 409로 거절했습니다(m-08 표).
  - `reject-stop.spec.ts`: 다른 모델을 가리킬 때의 기대가 실제 동작과 달랐습니다(m-08 표).
  - `criterion-change.spec.ts:647`(이번에 바꾸지 않은 기존 시험): `fetch failed: other side closed`. 동기 하위 프로세스 호출(`execFileSync`)이 Node의 이벤트 루프를 막는 동안 서버가 유휴 연결을 닫고, 다음 요청이 그 연결을 다시 써서 실패한 것입니다. 이전 차수에서 W17 첫 실행이 실패한 것과 같은 증상입니다. 이 파일의 두 호출을 비동기 `execFile`로 바꿨습니다.

  고친 뒤 실패했던 다섯 파일 전체를 다시 돌려 **25개 통과, 0개 실패**였습니다.
- **팀 서버 브라우저 시험(`web/e2e-team`).** `web/scripts/team-e2e.sh`가 임시 폴더에 띄운 자체 HTTPS 팀 서버로 돌려 **75개 통과, 2개 건너뜀, 0개 실패**(9.4분)였습니다. 운영 중인 팀 데모 서버와 그 자료에는 손대지 않았습니다.
- **변이 재확인.** 백엔드는 앞의 "기존 시험이 놓친 변이 67개"에 적었습니다(기준 61개 통과, 변이 70개 모두 잡힘, `dirty=[]`). 웹은 변이 실행기(`tsc`, vitest, `web/e2e`, `web/e2e-http` 층)로 W15·W16·W17을 실제 백엔드 층에서, W21을 가짜 어댑터 층에서 다시 돌렸습니다.
  - 먼저 변이 없이 각 시험을 돌려 통과했습니다(`line-review` 1개, `designate-field-comparison` 1개, `criterion-restriction` 1개, `field-evidence` 5개).
  - 변이를 넣자 네 변이 모두 해당 시험이 실패했습니다. W15는 첫 누름 뒤 확정 안내, W16은 사유 입력 비활성, W17은 저장 비활성, W21은 표본 사진의 모델 의견 감춤에서 실패했습니다.
  - 끝난 뒤 사본의 대상 파일에 남은 변이가 없었습니다(`dirty=[]`).
- **돌리지 않은 것.** `web/e2e-http`와 `web/e2e`의 나머지 파일, 도우미 브라우저 시험(`playwright.assistant.config.ts`)은 돌리지 않았습니다. 별도 GPU 서버에서는 아무것도 돌리지 않았습니다.
- **정리.** 개발 서버에서 이번에 시작한 전체 시험, 브라우저 시험, 임시 팀 서버, 변이 실행기 프로세스는 모두 끝났음을 확인했습니다. 마친 뒤 서버의 작업 사본과 임시 폴더를 지웠습니다.

### 남은 것

- **항목 5: 다른 작업자 세 명이 바꾸는 모듈로 변이 확장.** 대상은 이어받은 사람 합격, 두 번째 사람의 불일치, 관리자 예외, 도우미의 종류 변경 승인, 로그인 실패 횟수입니다. 코디네이터가 해당 브랜치의 병합을 알려 주면 시작합니다. 이 보고서를 쓰는 시점에는 그 알림이 없었습니다.
- **V12, F33.** 동등 변이라 시험으로 잡을 수 없습니다.
- **W17의 `restricted && allow` 조건만 따로.** 실제 서버에서 이 상태(현장 운영 중지 중 저장된 예외 유지)를 만들려면 자동 합격 뒤 사람이 놓친 불량을 확인하거나 표본 기한이 지나야 합니다. 이번 시나리오는 영역 보류로 최소 불량 수 낮추기 조건을 가려냅니다. 서버는 두 경우 모두 409 `limitation_changed`로 거절합니다.
- **동기 하위 프로세스 호출.** `execFileSync` 뒤에 서버 요청을 보내는 실제 백엔드 시험 파일이 6개 남아 있습니다(`calibration`, `evaluation-charts`, `evaluation-figures`, `line-example`, `routing`, `training-history`). 부하가 높으면 같은 연결 끊김으로 실패할 수 있습니다. 이번에는 실패한 `criterion-change.spec.ts`만 고쳤습니다.
- **백엔드 전체 시험에서 한 번씩 실패한 기존 시험 2개.** 위 실행 기록의 두 시험은 다시 돌리면 통과하지만, 순서나 시간에 따라 흔들립니다.
- **꾸민 응답을 남긴 곳.** 위 m-08 표에서 남겼다고 적은 곳입니다. 재진입의 역할과 두 조합, 표본 기한 없음, 재검 없는 검사 목록, 중지 기록의 불일치, 기준 판 번호 없음, 잘못된 시작 방식이 여기에 해당합니다. 모두 지금 서버가 이 시험의 경로로는 보내지 않는 응답 모양(이전 서버, 잘못된 저장값, 단일 사용자 서버의 역할, 두 응답의 불일치)이며, 시험에 그 이유를 적었습니다.

## 부록

### 부록 A: 백엔드 변이 전체 목록

"기존 시험" 칸의 "잡힘"은 줄 기록으로 고른 기존 시험이 실패한 경우이고, 오른쪽 칸은 처음 실패한 시험입니다(첫 실패에서 멈추므로 다른 시험도 잡았을 수 있습니다). "잡힘(전체 시험에서)"은 백엔드 시험 전체의 줄 기록으로 다시 골랐을 때 잡힌 경우입니다.

| id | 위치 | 넣은 고장 | 기존 시험 | 잡은 시험 또는 처리 |
|---|---|---|---|---|
| V01 | `backend/api/v2/verdict.py:49` | 확신이 낮은 예측의 재검을 뺌: 애매한 정상 예측이 합격 | 잡힘 | test_v2_evaluation_charts.py::test_web_fixture_is_the_servers_answer |
| V02 | `backend/api/v2/verdict.py:49` | 확신도 범위 검사를 뺌: NaN·범위 밖 확신도가 합격할 수 있음 | 잡힘 | test_quality_review_share.py::test_classification_review_share_and_invalid_scores |
| V03 | `backend/api/v2/verdict.py:51` | 허용하는 기본값: 확신 있는 예측은 모두 합격 | 잡힘 | test_api_v2.py::test_predict_holds_a_normal_top_label_without_prospective_evidence |
| V04 | `backend/api/v2/verdict.py:36` | 프로젝트 정상 이름표와 맞지 않으면 모델의 역할 이름으로 대신함 | 잡힘 | test_api_v2.py::test_verdict_rule |
| V05 | `backend/api/v2/verdict.py:63` | 자동 합격 보류를 판정 경로가 무시 | 잡힘 | test_acceptance_inspection_policy.py::test_a_held_pass_never_becomes_a_pass[NG] |
| V06 | `backend/api/v2/verdict.py:70` | 검출 기준값으로 보정값과 기본값 중 느슨한 쪽을 씀 | 잡힘 | test_v2_evaluation_charts.py::test_web_fixture_is_the_servers_answer |
| V07 | `backend/api/v2/verdict.py:79` | 경계 하나 어긋남: 재검 바닥값과 정확히 같은 상자가 합격 | 잡힘 | test_v2_evaluation_charts.py::test_web_fixture_is_the_servers_answer |
| V08 | `backend/api/v2/verdict.py:79` | 재검 바닥값을 .3에서 .4로 올림: 약한 상자가 합격 | 잡힘 | test_v2_evaluation_charts.py::test_web_fixture_is_the_servers_answer |
| V09 | `backend/api/v2/verdict.py:92` | 검증 놓친 수가 다른 판정을 셈(보고서에서 놓침이 가려짐) | 잡힘 | test_v2_evaluation_charts.py::test_web_fixture_is_the_servers_answer |
| V10 | `backend/api/v2/verdict.py:112` | 고른 기준값이 가장 높은 거짓 합격 점수와 같아 그 사진이 여전히 합격 | 잡힘 | test_v2_evaluation_charts.py::test_classification_preview_matches_the_server_rule_at_every_threshold |
| V11 | `backend/api/v2/verdict.py:105` | 경계 하나 어긋남: 기본 기준값과 정확히 같은 거짓 합격을 세지 않음 | 살아남음 | 새 시험 `test_a_false_pass_scored_exactly_at_the_default_cutoff_raises_the_cutoff` |
| V12 | `backend/api/v2/verdict.py:128` | 놓친 불량이 있는데 놓침 0의 상한을 보고 | 살아남음 | 동등: 고른 기준값은 정의상 놓친 불량을 남기지 않아 결과가 같음 |
| V13 | `backend/api/v2/verdict.py:144` | 빈 검출 지킴: 검증 불량 사진이 없어도 자동 합격 허용 | 잡힘 | test_operations_stage2.py::test_current_controls_at_publication[rule-NG-\ubd88\ud569\uaca9-watch] |
| V14 | `backend/api/v2/verdict.py:143` | 검출 합격 근거가 바닥값 근처의 놓침을 덜 셈 | 살아남음 | 새 시험 `test_detection_box_exactly_at_the_review_floor_goes_to_review` |
| V15 | `backend/api/v2/verdict.py:163` | 검출 검증 재생이 빈 검출 보류를 무시 | 잡힘 | test_v2_evaluation_charts.py::test_detection_preview_is_stricter_downwards |
| V16 | `backend/api/v2/verdict.py:163` | 검출 검증 재생이 상자 수 초과를 무시 | 잡힘 | test_v2_evaluation_charts.py::test_web_fixture_is_the_servers_answer |
| V17 | `backend/api/v2/verdict.py:47` | 확신도 없는 불량 이름표가 합격 | 잡힘 | test_api_v2.py::test_verdict_rule |
| A01 | `backend/api/v2/anomaly.py:65` | 이상 탐지: 기준값과 정확히 같은 점수가 합격 | 잡힘(전체 시험에서) | test_patchcore_policy.py::test_recall_first_includes_ties_and_failures |
| A02 | `backend/api/v2/anomaly.py:59` | 이상 탐지: NaN·범위 밖 점수를 유효하게 받음(NaN >= 기준이 거짓이라 합격) | 잡힘(전체 시험에서) | test_patchcore_policy.py::test_recall_first_includes_ties_and_failures |
| S01 | `backend/api/v2/sequential_gate.py:12` | 모두 놓친 묶음에서 놓침 상한을 0으로 보고 | 잡힘 | test_polish_safety.py::test_same_geometry_cannot_forget_a_confirmed_pass_miss |
| S02 | `backend/api/v2/sequential_gate.py:9` | 현장 불량이 없을 때 놓침 상한을 0으로 보고 | 잡힘 | test_day_one_routing.py::test_every_reject_is_sampled_at_one_hundred_percent |
| S03 | `backend/api/v2/sequential_gate.py:5` | 순차 검정의 증거 문턱을 95% 대신 50%로 씀 | 잡힘(전체 시험에서) | test_api_v2_report_cover.py::test_evidence_chart_keeps_the_actual_minimum_after_it_is_met |
| S04 | `backend/api/v2/sequential_gate.py:22` | 추가로 필요한 불량 수를 셀 때 놓침을 잡은 것으로 셈 | 살아남음 | 새 시험 `test_sequential_extra_defects_needed_reach_the_target_exactly` |
| C01 | `backend/api/v2/classification_gate.py:53` | 학습보다 느슨한 프로젝트 기준값을 받아들임 | 잡힘 | test_day_one_routing.py::test_project_cutoff_only_tightens_the_training_cutoff |
| C02 | `backend/api/v2/classification_gate.py:86` | 경계 하나 어긋남: 기준값과 정확히 같은 점수의 불량 묶음을 놓침으로 세지 않음 | 잡힘 | test_quality_review_share.py::test_release_bound_counts_parts_and_requires_59_independent_defects |
| C03 | `backend/api/v2/classification_gate.py:88` | 예측에 실패한 묶음을 잡은 불량으로 셈 | 살아남음 | 새 시험 `test_a_defect_group_with_a_failed_prediction_is_not_counted_as_caught` |
| C04 | `backend/api/v2/classification_gate.py:97` | 독립 불량이 없을 때 자동 합격을 엶 | 살아남음 | 새 시험 `test_no_independent_defect_group_keeps_automatic_pass_closed` |
| C05 | `backend/api/v2/classification_gate.py:61` | 정상 이름표가 둘인데 학습 기준값을 그대로 씀 | 살아남음 | 새 시험 `test_a_second_normal_class_withholds_the_binary_training_cutoff` |
| C06 | `backend/api/v2/classification_gate.py:102` | 켜져 있는 예외는 모델·기준값·근거 서명과 상관없이 허가 | 잡힘 | test_quality_review_share.py::test_override_is_specific_to_the_observed_release_evidence |
| C07 | `backend/api/v2/classification_gate.py:71` | 첫날 보정이 합격 기준값을 낮출 수 있음 | 잡힘 | test_day_one_calibration.py::test_calibrated_cutoffs_reach_the_policy_and_never_loosen_the_pass_cutoff |
| C08 | `backend/api/v2/classification_gate.py:15` | 분류 놓침 상한을 95% 상한 대신 중앙값으로 계산 | 잡힘 | test_quality_review_share.py::test_release_bound_counts_parts_and_requires_59_independent_defects |
| C09 | `backend/api/v2/classification_gate.py:103` | 역할이 바뀌어 무효가 된 기준값을 보류하지 않음 | 잡힘 | test_quality_review_share.py::test_reassigned_good_class_holds_pass_instead_of_requesting_more_defects |
| L01 | `backend/api/v2/localization_gate.py:25` | 잘린 검출 평가를 완전한 평가로 취급 | 잡힘 | test_v2_evaluation_charts.py::test_partial_detector_cannot_claim_zero_misses_even_if_all_locations_match[0.3] |
| L02 | `backend/api/v2/localization_gate.py:20` | 재검 구간 아래의 상자 수 초과를 무시 | 잡힘 | test_v2_evaluation_charts.py::test_partial_detector_cannot_claim_zero_misses_even_if_all_locations_match[0.5] |
| L03 | `backend/api/v2/localization_gate.py:56` | 공간 모델 정보만으로 현장 근거 없이 자동 합격을 엶 | 잡힘 | test_field_evidence.py::test_dense_pass_uses_prospective_confirmations_and_localization |
| L04 | `backend/api/v2/localization_gate.py:35` | 위치 근거 부족을 끝내 감지하지 못함 | 잡힘 | test_field_evidence.py::test_dense_pass_uses_prospective_confirmations_and_localization |
| F01 | `backend/api/v2/field_evidence.py:280` | 현장 불량이 없으면 확인된 것으로 셈 | 잡힘 | test_day_one_calibration.py::test_apply_and_roll_back_a_calibration_through_the_api |
| F02 | `backend/api/v2/field_evidence.py:288` | 중지(놓침·표본 기한 초과)가 자동 합격을 닫지 않음 | 잡힘 | test_field_evidence.py::test_sequential_bound_and_pending_sample_timeout |
| F03 | `backend/api/v2/field_evidence.py:290` | 알 수 없는 학습 입력이 막지 않음 | 잡힘 | test_v2_evaluation_charts.py::test_routing_forecast_answers_for_a_saved_classifier |
| F04 | `backend/api/v2/field_evidence.py:296` | 지정되지 않은 모델이 합격시킬 수 있음 | 살아남음 | 새 시험 `test_field_evidence_of_a_model_that_is_no_longer_designated_never_authorizes_a_pass` |
| F05 | `backend/api/v2/field_evidence.py:306` | 예외가 근거 서명과 상관없이 허가 | 살아남음 | 새 시험 `test_an_override_authorizes_only_the_exact_evidence_it_was_given_for` |
| F06 | `backend/api/v2/field_evidence.py:312` | 저장된 평가 보류를 무시 | 잡힘 | test_operating_model.py::test_manager_release_only_for_confirmed_rule[spatial-goodOnlyStartingMode-pass_while_unverified] |
| F07 | `backend/api/v2/field_evidence.py:201` | 표본 기한 초과가 자동 합격을 멈추지 않음 | 잡힘 | test_field_evidence.py::test_area_or_threshold_change_does_not_reset_stops |
| F08 | `backend/api/v2/field_evidence.py:201` | 미래 날짜 표본(시계 변경)이 멈추지 않음 | 잡힘 | test_field_evidence.py::test_area_or_threshold_change_does_not_reset_stops |
| F09 | `backend/api/v2/field_evidence.py:206` | 표본 밖 놓침을 순차 검정 상한으로 풀 수 있음 | 살아남음 | 새 시험 `test_a_miss_outside_the_audit_sample_cannot_be_outgrown_by_later_catches` |
| F10 | `backend/api/v2/field_evidence.py:210` | 확인된 놓침 중지가 목표의 4배에서 풀림 | 잡힘 | test_field_evidence.py::test_reopening_legacy_review_cache_keeps_the_audit_clock_and_miss_stop |
| F11 | `backend/api/v2/field_evidence.py:510` | 자동 합격 중지 중에 표본이 아닌 사진을 합격시킴 | 잡힘 | test_day_one_routing.py::test_nothing_turns_a_held_photo_into_a_pass |
| F12 | `backend/api/v2/field_evidence.py:521` | 보류·표본 사진이 모델 판정을 유지(합격이 그대로 합격) | 잡힘 | test_operations_stage2.py::test_a_b_a_holds_real_intake_paths[watch] |
| F13 | `backend/api/v2/field_evidence.py:506` | 표본으로 뽑힌 불합격을 사람에게 보내지 않음 | 잡힘 | test_day_one_routing.py::test_every_reject_is_sampled_at_one_hundred_percent |
| F14 | `backend/api/v2/field_evidence.py:460` | 재지정된 모델의 새 사진을 보류하지 않음 | 잡힘 | test_field_evidence.py::test_redesignation_keeps_stop_visible_and_reviews_new_arrivals |
| F15 | `backend/api/v2/field_evidence.py:468` | 재지정 전에 받은 사진을 새 표본에 셈 | 살아남음 | 새 시험 `test_a_photo_received_before_redesignation_is_held_even_when_the_new_period_is_open` |
| F16 | `backend/api/v2/field_evidence.py:478` | 지정되지 않은 모델의 근거를 셈 | 살아남음 | 새 시험 `test_photos_scored_by_a_model_that_is_not_designated_never_count_as_its_field_evidence` |
| F17 | `backend/api/v2/field_evidence.py:455` | 열린 뒤 표본을 뽑지 않음(놓침을 볼 수 없음) | 잡힘 | test_field_evidence.py::test_audit_miss_notice_close_and_reopen |
| F18 | `backend/api/v2/field_evidence.py:482` | 보류된 사진을 자동 합격으로 기록 | 살아남음 | 다른 방어: 호출부(inspection.py:720, line_inference.py:292)가 automaticPass를 최종 판정으로 다시 계산 → 13차: 잡힘 `test_a_photo_assigned_while_automatic_pass_is_stopped_is_never_recorded_as_an_automatic_pass` |
| F19 | `backend/api/v2/field_evidence.py:124` | 무효 기준값으로도 현장 근거가 쌓임 | 잡힘 | test_quality_review_share.py::test_reassigned_good_class_holds_pass_instead_of_requesting_more_defects |
| F20 | `backend/api/v2/field_evidence.py:150` | 고정한 처리 방식이 나중 규칙의 승인을 빌려 씀 | 잡힘 | test_operating_model.py::test_manager_release_only_for_confirmed_rule[spatial-goodOnlyStartingMode-pass_while_unverified] |
| F21 | `backend/api/v2/field_evidence.py:152` | 끈 관리자 예외가 계속 적용 | 살아남음 | 새 시험 `test_a_withdrawn_manager_exception_no_longer_releases_automatic_pass` |
| F22 | `backend/api/v2/field_evidence.py:327` | 표본 사진이 앞선 판정을 이어받음 | 잡힘 | test_inspection_carry.py::test_audit_sample_is_reviewed_again_and_recorded_separately |
| F23 | `backend/api/v2/field_evidence.py:395` | 잘린 검출을 유효한 현장 근거로 셈 | 살아남음 | 새 시험 `test_truncated_or_unknown_class_results_are_not_valid_field_scores` |
| F24 | `backend/api/v2/field_evidence.py:396` | 모르는 분류 결과를 유효한 현장 점수로 셈 | 살아남음 | 새 시험 `test_truncated_or_unknown_class_results_are_not_valid_field_scores` |
| F25 | `backend/api/v2/field_evidence.py:670` | 보류 기간에 합격했을 불량을 놓침으로 세지 않음 | 잡힘 | test_day_one_routing.py::test_unconfirmed_rejects_neither_count_nor_wait_and_confirmed_ones_count |
| F26 | `backend/api/v2/field_evidence.py:676` | 대기 중인 두 번째 의견이 유리한 근거를 줌 | 잡힘 | test_field_evidence.py::test_reopening_legacy_review_cache_keeps_the_audit_clock_and_miss_stop |
| F27 | `backend/api/v2/field_evidence.py:678` | 관찰된 자동 합격 놓침을 기록하지 않음 | 잡힘 | test_polish_safety.py::test_same_geometry_cannot_forget_a_confirmed_pass_miss |
| F28 | `backend/api/v2/field_evidence.py:728` | 현장 상한에 놓침을 세지 않음 | 잡힘 | test_day_one_routing.py::test_unconfirmed_rejects_neither_count_nor_wait_and_confirmed_ones_count |
| F29 | `backend/api/v2/field_evidence.py:729` | 표본 밖 불량 확인을 잡은 불량으로 셈 | 살아남음 | 새 시험 `test_a_part_that_also_passed_unsampled_is_not_counted_as_a_caught_defect` |
| F30 | `backend/api/v2/field_evidence.py:730` | 앞선 재검이 대기 중인데 잡은 불량을 셈 | 잡힘 | test_day_one_routing.py::test_an_unreviewed_pass_candidate_still_blocks_later_confirmed_rejects |
| F31 | `backend/api/v2/field_evidence.py:644` | 이월된 판정을 새 근거로 셈 | 잡힘 | test_inspection_carry.py::test_carried_rows_never_count_in_field_summary |
| F32 | `backend/api/v2/field_evidence.py:706` | 제외한(학습용) 사진을 현장 근거로 셈 | 잡힘 | test_field_evidence.py::test_frozen_membership_and_unfinished_reviews |
| F33 | `backend/api/v2/field_evidence.py:284` | 양품만 쓰는 시작 방식에서 놓침이 관찰된 뒤에도 합격을 유지 | 살아남음 | 다른 방어: 관찰된 놓침은 stop_reason이 따로 중지 → 13차: 동등 변이로 다시 나눔(부록 C) |
| F34 | `backend/api/v2/field_evidence.py:294` | 재진입 근거 요건을 무시 | 잡힘 | test_field_evidence.py::test_redesignation_keeps_stop_visible_and_reviews_new_arrivals |
| F35 | `backend/api/v2/field_evidence.py:471` | 합격할 사진을 불합격 흐름에 넣을 수 있음 | 살아남음 | 안전 방향: 불합격 흐름의 합격 후보는 route가 사람에게 보내거나 불합격으로 둠 → 13차: 잡힘 `test_a_pass_candidate_is_never_put_in_the_reject_stream` |
| D01 | `backend/api/v2/designation.py:945` | 경계 하나 어긋남: 최소 불량 수보다 하나 적어도 자동 합격을 엶 | 잡힘 | test_operations_stage2.py::test_current_controls_at_publication[minimum-OK-\uc7ac\uac80-folder] |
| D02 | `backend/api/v2/designation.py:945` | 합격 기준이 놓친 위치를 무시 | 잡힘 | test_missed_count_surfaces.py::test_location_misses_alone_still_warn_and_keep_automatic_pass_closed |
| D03 | `backend/api/v2/designation.py:945` | 합격 기준이 놓친 불량을 무시 | 잡힘 | test_operating_model.py::test_stored_automatic_pass_criterion[30-1-held] |
| D04 | `backend/api/v2/designation.py:931` | 정상 이름표가 필요한데 합격 기준을 엶 | 잡힘 | test_normal_label_upgrade.py::test_unresolved_role_stops_line_and_never_inherits_a_pass_until_chosen[labels1] |
| D05 | `backend/api/v2/designation.py:936` | 서면 사유 없는 관리자 예외로 엶 | 살아남음 | 새 시험 `test_manager_exception_needs_a_written_reason_and_an_override_needs_this_model` |
| D06 | `backend/api/v2/designation.py:938` | 다른 모델에 준 예외가 이 모델을 엶 | 살아남음 | 새 시험 `test_manager_exception_needs_a_written_reason_and_an_override_needs_this_model` |
| D07 | `backend/api/v2/designation.py:367` | 위치 놓침에 사유를 요구하지 않음 | 잡힘 | test_operating_model.py::test_stored_segmentation_uses_the_frozen_photo_verdicts_and_matches |
| D08 | `backend/api/v2/designation.py:387` | 혼동 행렬의 놓침을 불량→불량 칸으로 셈 | 잡힘 | test_missed_count_surfaces.py::test_classification_has_no_location_count |
| D09 | `backend/api/v2/designation.py:390` | 잘린 검출 평가를 저장 근거로 씀 | 잡힘 | test_v2_evaluation_charts.py::test_partial_detector_cannot_claim_zero_misses_even_if_all_locations_match[0.5] |
| D10 | `backend/api/v2/designation.py:409` | 점수 없는 이상 탐지 불량을 말없이 뺌 | 살아남음 | 새 시험 `test_an_unscored_anomaly_defect_makes_the_stored_evaluation_unknown` |
| D11 | `backend/api/v2/designation.py:884` | 큰 묶음이 놓침이 있는 묶음을 가림 | 잡힘 | test_operating_model.py::test_stored_segmentation_uses_the_frozen_photo_verdicts_and_matches |
| D12 | `backend/api/v2/designation.py:879` | 측정하지 않은 시험용 불량을 무시 | 살아남음 | 새 시험 `test_an_unmeasured_held_out_defect_keeps_the_stored_evaluation_unknown` |
| D13 | `backend/api/v2/designation.py:706` | 불량을 놓친 모델을 서면 사유 없이 지정 | 잡힘 | test_operating_model.py::test_new_project_designates_nothing_implicitly_and_records_each_designation |
| D14 | `backend/api/v2/designation.py:713` | 지정 쓰기가 운영 모델 판 번호 확인을 건너뜀 | 살아남음 | 새 시험 `test_designation_refuses_when_the_operating_model_changes_during_its_preview` |
| D15 | `backend/api/v2/designation.py:328` | 감시·라인에 아무 모델이나 받음 | 잡힘 | test_operating_model.py::test_watch_and_line_refuse_a_model_never_designated |
| D16 | `backend/api/v2/designation.py:193` | 재지정이 재진입 기간을 시작하지 않음 | 잡힘 | test_operations_stage2.py::test_a_b_a_holds_real_intake_paths[folder] |
| D17 | `backend/api/v2/designation.py:1001` | 합격 기준 완화가 영역·중지·역할 확인을 건너뜀 | 잡힘 | test_inspection_region.py::test_changed_rule_revokes_exception_and_missed_defect_blocks_a_new_one |
| D18 | `backend/api/v2/designation.py:1002` | 합격 기준 완화가 규칙 판 번호를 무시 | 잡힘 | test_operating_model.py::test_manager_release_only_for_confirmed_rule[classification_or_anomaly-targetReviewShare-0.2] |
| D19 | `backend/api/v2/designation.py:1022` | 확인 문구 입력 없이 완화 | 잡힘(전체 시험에서) | test_operations_criterion.py::test_both_criterion_routes_bind_a_relaxation_to_the_review_and_typed_phrase[/pass-criterion] |
| D20 | `backend/api/v2/designation.py:1120` | 합격 기준이 보류인데 현장 정책을 열림으로 보임 | 살아남음 | 새 시험 `test_the_operating_evidence_view_reports_a_held_pass_criterion_as_held` |
| D21 | `backend/api/v2/designation.py:727` | 지정이 이전 관리자 예외를 유지 | 잡힘 | test_operating_model.py::test_concurrent_criterion_updates_preserve_history_and_bind_exception |
| D22 | `backend/api/v2/designation.py:348` | 잘못된(음수) 놓친 수를 받음 | 살아남음 | 안전 방향: pass_criterion이 missed == 0을 요구하므로 음수 놓침은 보류 → 13차: 잡힘 `test_stored_miss_counts_outside_zero_to_the_defect_count_are_not_evaluation_facts` |
| D23 | `backend/api/v2/designation.py:402` | 사진 판정이 없는 옛 검출 결과를 놓침 0으로 셈 | 잡힘 | test_operating_model.py::test_recorded_defect_counts_use_the_same_unit_across_tasks[1] |
| D24 | `backend/api/v2/designation.py:941` | 영역을 고친 뒤에도 옛 허용이 남음 | 잡힘 | test_inspection_region.py::test_field_confirmation_and_approval_belong_to_the_scored_area |
| I01 | `backend/api/v2/inspection.py:602` | 검사 중 철회된 예외로 계속 합격 | 줄 기록 밖 | 새 시험 `test_an_override_revoked_while_a_run_is_scoring_holds_the_pass` |
| I02 | `backend/api/v2/inspection.py:678` | 현장 배정 없는 합격이 그대로 합격 | 살아남음 | 새 시험 `test_a_pass_during_the_reentry_period_is_held_even_without_a_field_policy` |
| I03 | `backend/api/v2/inspection.py:680` | 검사 중 지정되지 않은 모델이 합격시킴 | 살아남음 | 다른 방어: 같은 반복의 지정 교차 분기(inspection.py:704)와 겹침 → 13차: 잡힘 `test_a_photo_held_because_another_model_was_designated_carries_no_pass_criterion` |
| I04 | `backend/api/v2/inspection.py:689` | 검사가 합격 기준 보류를 무시 | 잡힘 | test_hold_reasons_across_paths.py::test_a_model_pass_is_held_with_the_same_reason_on_every_path[True-True-\uc7ac\uac80-pass_candidate_held-watch] |
| I05 | `backend/api/v2/inspection.py:691` | 검사가 영역 보류를 무시 | 잡힘 | test_inspection_region.py::test_run_holds_passes_when_the_model_was_not_evaluated_with_the_region |
| I06 | `backend/api/v2/inspection.py:693` | 시험 실행이 사진을 합격시킴 | 살아남음 | 새 시험 `test_a_trial_run_never_passes_a_photo` |
| I07 | `backend/api/v2/inspection.py:695` | 정상 이름표가 필요해도 보류하지 않음 | 잡힘 | test_normal_label_upgrade.py::test_unresolved_role_stops_line_and_never_inherits_a_pass_until_chosen[labels0] |
| I08 | `backend/api/v2/inspection.py:701` | 검사 중 정상 역할이 바뀌어도 옛 합격 유지 | 잡힘 | test_day_one_routing.py::test_role_change_between_prediction_and_publication_holds_folder_and_line |
| I09 | `backend/api/v2/inspection.py:707` | 검사 중 지정·합격 규칙이 바뀌어도 합격 유지 | 잡힘 | test_inspection_carry.py::test_running_inspection_uses_new_target_on_next_photo |
| I10 | `backend/api/v2/inspection.py:673` | 표본 사진이 앞선 사람 판정을 이어받음 | 잡힘 | test_inspection_carry.py::test_audit_sample_is_reviewed_again_and_recorded_separately |
| I11 | `backend/api/v2/inspection.py:2011` | 읽을 수 없는 사진을 합격으로 확정할 수 있음 | 잡힘 | test_photo_input_safety.py::test_staged_photos_never_reach_the_model_or_an_operator_pass |
| I12 | `backend/api/v2/inspection.py:1990` | 확정이 행 판 번호를 무시 | 잡힘 | test_inspection_carry.py::test_review_can_confirm_or_overturn_an_automatic_detection_reject |
| I13 | `backend/api/v2/inspection.py:1986` | 확정이 정책 변경을 무시 | 잡힘 | test_legacy_model_inputs.py::test_upgrade_holds_old_model_even_after_the_bad_photo_was_excluded[True] |
| I14 | `backend/api/v2/inspection.py:2001` | 예외 없이 자동 불합격을 합격으로 확정할 수 있음 | 잡힘 | test_inspection_carry.py::test_review_can_confirm_or_overturn_an_automatic_detection_reject |
| I15 | `backend/api/v2/inspection.py:1996` | 중지된 모델에서 판 번호 없이 확정 | 잡힘 | test_legacy_model_inputs.py::test_upgrade_holds_old_model_even_after_the_bad_photo_was_excluded[True] |
| I16 | `backend/api/v2/inspection.py:1254` | 입력이 무효인 사진이 이전 합격 판정을 유지 | 잡힘 | test_camera_preview_upgrade.py::test_existing_hold_restores_the_actual_human_result_and_never_replays_it[still-blocked] |
| I17 | `backend/api/v2/inspection.py:1241` | 처리하지 못한 사진의 옛 합격 확정을 합격으로 보임 | 살아남음 | 새 시험 `test_a_failed_photo_is_never_emitted_with_an_old_pass_decision` |
| I18 | `backend/api/v2/inspection.py:1946` | 재검 저장이 프로젝트 잠금을 건너뜀 | 잡힘 | test_inspection_runs.py::test_overlapping_review_commits_verify_every_revision_and_keep_both_ledgers_atomic[False] |
| I19 | `backend/api/v2/inspection.py:267` | 검사 중 합격 규칙 변경을 감지하지 못함 | 잡힘 | test_operations_stage2.py::test_current_controls_at_publication[rule-OK-\uc7ac\uac80-folder] |
| I20 | `backend/api/v2/inspection.py:257` | A→B→A 재지정을 감지하지 못함 | 살아남음 | 새 시험 `test_redesignating_the_same_model_during_a_run_counts_as_a_designation_change` |
| I21 | `backend/api/v2/inspection.py:1215` | 보류된 양품 사진을 보류된 합격 후보로 세지 않음 | 잡힘 | test_inspection_runs.py::test_segmentation_review_reason_distinguishes_a_hold_from_a_score_in_the_band |
| I23 | `backend/api/v2/inspection.py:649` | 무효 점수가 현장 근거에 들어감 | 살아남음 | 새 시험 `test_a_folder_pass_whose_score_cannot_count_as_field_evidence_is_held_under_a_field_rule` |
| E01 | `backend/api/v2/inspection_evidence.py:96` | 다른 근거에 판정을 이월 | 잡힘 | test_inspection_carry.py::test_held_model_any_difference_requires_review[cutoff] |
| E02 | `backend/api/v2/inspection_evidence.py:94` | 시험 실행의 판정을 운영 검사로 이월 | 잡힘 | test_inspection_carry.py::test_trial_and_operating_decisions_cannot_carry_a_pass_across_designation[True] |
| E03 | `backend/api/v2/inspection_evidence.py:97` | 앞선 보류를 이월하지 않음 | 잡힘 | test_inspection_carry.py::test_recheck_keeps_the_source_photo_through_copies_and_preserves_category_meaning |
| E04 | `backend/api/v2/inspection_evidence.py:104` | 바뀐 근거에서 확정된 불량 영역을 말없이 버림 | 잡힘 | test_inspection_carry.py::test_changed_region[confirm-True-regions0] |
| E05 | `backend/api/v2/inspection_evidence.py:90` | 삭제한 검사의 판정을 이월 | 잡힘 | test_inspection_carry.py::test_carried_pass_is_held_when_a_source_disappears_during_inspection[region] |
| E06 | `backend/api/v2/inspection_evidence.py:115` | 정확한 근거 없이 이월 | 잡힘 | test_inspection_carry.py::test_changed_photo[NG-True] |
| E07 | `backend/api/v2/inspection_evidence.py:54` | 정책이 근거 지문에 들어가지 않음 | 잡힘 | test_inspection_carry.py::test_pixels_model_runtime_and_policy_are_all_required |
| E08 | `backend/api/v2/inspection_evidence.py:59` | 모델 실행 정보 없이 지문을 만듦 | 살아남음 | 새 시험 `test_carry_evidence_needs_a_runtime_identity_and_covers_the_policy_state` |
| E09 | `backend/api/v2/inspection_evidence.py:154` | 무효 근거에서 합격을 복사 | 잡힘 | test_legacy_model_inputs.py::test_old_watch_holds_only_affected_models_before_carry_or_export[inspection] |
| E10 | `backend/api/v2/inspection_evidence.py:54` | 정책 상태(기준값, 영역)가 지문에 들어가지 않음 | 살아남음 | 새 시험 `test_carry_evidence_needs_a_runtime_identity_and_covers_the_policy_state` |
| E11 | `backend/api/v2/inspection_evidence.py:100` | 영역 판정을 시험 실행과 운영 검사 사이에 이월 | 살아남음 | 새 시험 `test_region_decisions_from_a_trial_run_are_not_carried_into_an_operating_inspection` |
| E12 | `backend/api/v2/inspection_evidence.py:31` | 심볼릭 링크 모델 파일을 믿음 | 살아남음 | 새 시험 `test_a_symlinked_model_file_has_no_runtime_identity` |
| R01 | `backend/api/v2/inspection_region.py:454` | 이전 합격 규칙에 준 승인을 인정 | 살아남음 | 새 시험 `test_an_approval_given_under_an_earlier_pass_rule_no_longer_releases_automatic_pass` |
| R02 | `backend/api/v2/inspection_region.py:458` | 다른 영역에 준 승인을 인정 | 잡힘 | test_inspection_region.py::test_field_confirmation_and_approval_belong_to_the_scored_area |
| R03 | `backend/api/v2/inspection_region.py:477` | 다른 영역으로 받은 사진이 합격 | 살아남음 | 새 시험 `test_a_run_admitted_under_another_inspection_region_is_held` |
| R04 | `backend/api/v2/inspection_region.py:411` | 놓침이 있는 영역 재평가로 보류가 풀림 | 잡힘 | test_inspection_region.py::test_changed_rule_revokes_exception_and_missed_defect_blocks_a_new_one |
| R05 | `backend/api/v2/inspection_region.py:412` | 재평가 없이 바뀐 영역으로 보류가 풀림 | 잡힘 | test_inspection_region.py::test_masked_training_reevaluation_and_designation_hold |
| R06 | `backend/api/v2/inspection_region.py:305` | 불량 없는 묶음을 놓침 0으로 측정했다고 셈 | 잡힘 | test_inspection_region.py::test_region_cannot_clear_on_only_good_or_inconsistent_calls[classification-good0-bad0] |
| R07 | `backend/api/v2/inspection_region.py:330` | 저장된 사진별 놓침 표시를 대조하지 않음 | 살아남음 | 새 시험 `test_a_region_reevaluation_must_agree_with_the_frozen_answers_on_every_miss` |
| R08 | `backend/api/v2/inspection_region.py:334` | 놓침 합계를 대조하지 않음 | 살아남음 | 새 시험 `test_a_region_reevaluation_must_agree_with_the_frozen_answers_on_every_miss` |
| R09 | `backend/api/v2/inspection_region.py:301` | 실패한 예측을 측정한 것으로 셈 | 잡힘 | test_inspection_region.py::test_reassessment_requires_readable_scores_and_an_intact_manifest |
| R10 | `backend/api/v2/inspection_region.py:446` | 영역 보류 중에 예외를 허용 | 잡힘 | test_inspection_region.py::test_same_region_reevaluation_miss_keeps_approval_and_export_on_hold |
| R11 | `backend/api/v2/inspection_region.py:434` | 현장 중지 중에 예외를 허용 | 살아남음 | 새 시험 `test_relaxing_the_criterion_is_refused_while_the_model_is_stopped` |
| R12 | `backend/api/v2/inspection_region.py:363` | 영역 평가 뒤 정상 이름표 변경을 무시 | 잡힘 | test_inspection_region.py::test_region_zero_for_another_normal_label_cannot_clear_approval |
| R13 | `backend/api/v2/inspection_region.py:421` | 읽을 수 없는 영역 평가를 보류 없음으로 취급 | 잡힘 | test_polish_safety.py::test_missing_model_record_cannot_clear_region_hold |
| R14 | `backend/api/v2/inspection_region.py:443` | 다른 정상 분류로 받은 승인을 인정 | 잡힘 | test_day_one_routing.py::test_project_normal_role_never_falls_back_to_a_previous_model_class |
| R15 | `backend/api/v2/inspection_region.py:386` | 알 수 없는 평가 기하를 건너뜀(옛 승인이 되살아남) | 잡힘 | test_inspection_region.py::test_reassessment_requires_readable_scores_and_an_intact_manifest |
| DR01 | `backend/api/v2/drift.py:132` | 합격→불합격 비율의 분모에 재검 사진이 섞임(놓침이 가려짐) | 살아남음 | 새 시험 `test_drift_pass_to_fail_rate_counts_only_model_passes_and_keeps_unscored_misses` |
| DR02 | `backend/api/v2/drift.py:146` | 변화 감지 경보가 한도의 1.5배에서만 울림 | 살아남음 | 새 시험 `test_drift_alerts_just_above_the_limit_and_for_inputs_that_drift_downwards` |
| DR03 | `backend/api/v2/drift.py:155` | 입력이 어두워지거나 흐려지는 쪽 변화는 경보하지 않음 | 살아남음 | 새 시험 `test_drift_alerts_just_above_the_limit_and_for_inputs_that_drift_downwards` |
| DR04 | `backend/api/v2/drift.py:158` | 확인된 합격이 없는 날을 한도 안으로 보임 | 살아남음 | 새 시험 `test_drift_day_without_reviewed_passes_is_unknown_and_limits_stay_within_range` |
| DR05 | `backend/api/v2/drift.py:220` | 변화 감지 한도 저장이 판 번호를 무시(변경 유실) | 잡힘 | test_v2_drift.py::test_drift_settings_keep_other_limits_and_reject_a_stale_edit |
| DR06 | `backend/api/v2/drift.py:22` | 100%를 넘는 재검률 한도를 받음(경보가 울리지 않음) | 잡힘(전체 시험에서) | test_v2_drift.py::test_drift_settings_keep_other_limits_and_reject_a_stale_edit |
| DR07 | `backend/api/v2/drift.py:141` | 모르는 모델 판정을 아는 것으로 셈 | 잡힘 | test_v2_drift.py::test_drift_distinguishes_category_names_from_human_pass_fail_and_pending_work |
| DR08 | `backend/api/v2/drift.py:133` | 점수 없는 합격→불합격 놓침을 뺌 | 살아남음 | 새 시험 `test_drift_pass_to_fail_rate_counts_only_model_passes_and_keeps_unscored_misses` |
| DR09 | `backend/api/v2/drift.py:247` | 운영 모델이 아닌 모델에 변화 감지 경보 | 살아남음 | 남음: minor m-03 (운영 모델이 아닌 모델의 경보, 잡음) → 13차: 잡힘 `test_drift_alerts_are_sent_only_for_the_operating_model` |
| DR10 | `backend/api/v2/drift.py:253` | 다시 계산할 때마다 경보를 다시 보냄 | 잡힘 | test_v2_drift.py::test_webhook_once_per_model_day_metric |
| K01 | `backend/api/v2/calibration.py:302` | 경계 하나 어긋남: 합격 기준값과 정확히 같은 불량이 기준값을 올리지 않음 | 살아남음 | 새 시험 `test_a_confirmed_defect_scored_exactly_at_the_pass_cutoff_raises_it` |
| K02 | `backend/api/v2/calibration.py:310` | 올린 기준값이 불량 점수와 같아 그 사진이 여전히 합격 | 잡힘 | test_day_one_calibration.py::test_ambiguous_duplicate_cannot_release_calibration[2026-01-01T09:04:00+09:00] |
| K03 | `backend/api/v2/calibration.py:308` | 확신도 1의 불량을 막는 사례로 보고하지 않음 | 잡힘 | test_day_one_calibration.py::test_pass_cutoff_is_only_raised |
| K04 | `backend/api/v2/calibration.py:386` | 불합격 안전 중지가 한도의 4배에서 작동 | 잡힘 | test_day_one_calibration.py::test_sampled_rejects_overturned_suspend_automatic_rejection_once_with_an_alert |
| K05 | `backend/api/v2/calibration.py:429` | 자동 불합격의 보정 보류를 무시 | 잡힘 | test_day_one_calibration.py::test_a_calibration_hold_routes_every_reject_to_a_person |
| K06 | `backend/api/v2/calibration.py:699` | 지정되지 않은 모델에 보정을 제안 | 살아남음 | 남음: minor m-02 (미리 보기만, 적용은 designation_changed로 거절) → 13차: 잡힘 `test_calibration_for_a_model_that_is_not_operating_is_never_ready_to_apply` |
| K07 | `backend/api/v2/calibration.py:708` | 서로 맞지 않는 확인을 맞춤에 씀 | 잡힘 | test_day_one_calibration.py::test_ambiguous_duplicate_cannot_release_calibration[2026-01-01T09:04:00+09:00] |
| K08 | `backend/api/v2/calibration.py:167` | 학습 사진을 확인 건수에 셈 | 살아남음 | 새 시험 `test_a_photo_the_model_was_trained_or_evaluated_on_is_not_a_calibration_confirmation` |
| K09 | `backend/api/v2/calibration.py:824` | 보정 적용이 미리 보기 판 번호를 무시 | 잡힘 | test_day_one_calibration.py::test_apply_binds_a_reconfirmation_but_tolerates_unreviewed_intake[True] |
| K10 | `backend/api/v2/calibration.py:380` | 조기 경고가 두 번째 확인을 기다리는 첫 판정을 무시 | 잡힘 | test_day_one_calibration.py::test_provisional_rejects_keep_early_stops_without_padding_the_sample |
| K11 | `backend/api/v2/calibration.py:450` | 불합격 보류를 검사에 적용하지 않음 | 잡힘 | test_day_one_calibration.py::test_a_suspended_model_sends_rejects_to_review_in_inspection |
| K12 | `backend/api/v2/calibration.py:172` | 다른 영역의 확인을 씀 | 잡힘 | test_day_one_calibration.py::test_calibration_uses_only_confirmations_for_this_region_and_refuses_a_stale_screen |
| LI01 | `backend/api/v2/line_inference.py:195` | 중지 표시가 없으면 열림으로 취급 | 살아남음 | 새 시험 `test_a_line_pass_is_held_when_the_policy_does_not_say_automatic_pass_is_open` |
| LI02 | `backend/api/v2/line_inference.py:195` | 라인에서 철회된 예외로 계속 합격 | 살아남음 | 새 시험 `test_a_line_pass_is_held_when_the_override_is_revoked_while_scoring` |
| LI03 | `backend/api/v2/line_inference.py:211` | 근거가 바뀐 라인 사진을 보류하지 않음 | 줄 기록 밖 | 새 시험 `test_a_line_photo_a_person_rejected_is_never_passed_when_its_evidence_changed` |
| LI04 | `backend/api/v2/line_inference.py:293` | 현장 배정 없는 라인 합격 | 살아남음 | 새 시험 `test_a_line_pass_whose_score_cannot_count_as_field_evidence_is_held_under_a_field_rule` |
| LI05 | `backend/api/v2/line_inference.py:302` | 라인에서 지정되지 않은 모델이 합격시킴 | 잡힘 | test_operations_stage2.py::test_model_change_before_line_publication_holds_non_field_pass |
| LI06 | `backend/api/v2/line_inference.py:322` | 라인이 합격 기준 보류를 무시 | 잡힘 | test_operations_stage2.py::test_current_controls_at_publication[minimum-OK-\uc7ac\uac80-line] |
| LI07 | `backend/api/v2/line_inference.py:313` | 추론과 게시 사이의 영역 변경을 무시 | 잡힘 | test_hold_reasons_across_paths.py::test_line_region_changes_while_scoring |
| LI08 | `backend/api/v2/line_inference.py:328` | 라인에서 삭제한 검사의 판정을 이월 | 잡힘 | test_line_inference.py::test_line_rechecks_if_source_deleted_before_commit[photo] |
| LI09 | `backend/api/v2/line_inference.py:334` | 요청 중 지정·규칙이 바뀌어도 합격 유지 | 잡힘 | test_operations_stage2.py::test_current_controls_at_publication[rule-OK-\uc7ac\uac80-line] |
| LI10 | `backend/api/v2/line_inference.py:411` | 규칙 변경 뒤 같은 요청에 옛 합격을 돌려줌 | 잡힘 | test_operations_stage2.py::test_current_controls_at_publication[none-OK-\ud569\uaca9-line] |
| LI11 | `backend/api/v2/line_inference.py:416` | 지정이 풀린 모델의 옛 합격을 돌려줌 | 살아남음 | 새 시험 `test_a_replayed_line_pass_of_a_model_no_longer_designated_is_refused` |
| LI12 | `backend/api/v2/line_inference.py:522` | 라인 확정이 판 번호를 무시 | 잡힘 | test_line_inference.py::test_line_queue_includes_scored_rechecks_without_field_evidence_and_verifies_the_original |
| LI13 | `backend/api/v2/line_inference.py:513` | 라인 확정이 다른 검토자의 배정을 무시 | 살아남음 | 남음: minor m-01 (다른 검토자 배정 무시, 판 번호 비교는 남음) → 13차: 잡힘 `test_a_line_recheck_claimed_while_a_confirmation_waits_cannot_be_confirmed_over_the_claimant` |
| LI14 | `backend/api/v2/line_inference.py:524` | 보관한 사진을 확인하지 않고 라인 확정 | 잡힘 | test_line_inference.py::test_line_queue_includes_scored_rechecks_without_field_evidence_and_verifies_the_original |
| LI15 | `backend/api/v2/line_inference.py:131` | 정상 이름표가 필요한데 라인 모델을 준비 | 잡힘 | test_normal_label_upgrade.py::test_unresolved_role_stops_line_and_never_inherits_a_pass_until_chosen[labels0] |
| LI16 | `backend/api/v2/line_inference.py:286` | 라인 표본 사진이 이월 판정을 유지 | 살아남음 | 새 시험 `test_a_line_audit_sample_is_reviewed_even_when_an_earlier_decision_exists` |
| LI17 | `backend/api/v2/line_inference.py:260` | 라인 요청 중 지정 변경을 감지하지 못함 | 살아남음 | 새 시험 `test_a_line_photo_scored_across_a_redesignation_of_the_same_model_goes_to_a_person` |
| P01 | `backend/api/v2/photo_format.py:33` | 16비트 회색조(I;16)를 받음 | 살아남음 | 다른 방어: TIFF 비트 깊이 태그와 PNG 타일 검사가 같은 사진을 거절(Pillow 12.3에서 확인) → 13차: 잡힘 `test_any_sixteen_bit_grey_image_is_refused_by_its_mode_alone` |
| P02 | `backend/api/v2/photo_format.py:38` | 16비트 컬러 TIFF를 받음 | 살아남음 | 새 시험 `test_a_sixteen_bit_colour_tiff_is_refused_before_it_is_read_as_eight_bit_rgb` |
| P03 | `backend/api/v2/photo_format.py:40` | 16비트 PNG를 받음 | 잡힘 | test_photo_input_safety.py::test_depth_check_precedes_implicit_conversion_to_eight_bit_rgb |
| P04 | `backend/api/v2/photo_format.py:29` | 여러 프레임 파일을 받음 | 잡힘 | test_acceptance_input.py::test_a_line_request_never_passes_a_clipped_or_incomplete_photo |
| P05 | `backend/api/v2/photo_format.py:10` | 추가 프레임이 든 MPO를 받음 | 살아남음 | 새 시험 `test_a_camera_preview_file_with_an_unlisted_extra_frame_is_not_one_photo` |
| P06 | `backend/api/v2/photo_format.py:19` | MPO의 두 번째 프레임은 무엇이든 미리보기로 취급 | 잡힘 | test_camera_preview_upgrade.py::test_existing_hold_restores_the_actual_human_result_and_never_replays_it[still-blocked] |
| P07 | `backend/api/v2/original_input.py:42` | 읽을 수 있는 형식은 무엇이든 받음 | 잡힘 | test_acceptance_input.py::test_the_content_decides_the_format_and_only_accepted_formats_are_decoded |
| P08 | `backend/api/v2/original_input.py:46` | 합성 이미지를 원본으로 받음 | 잡힘 | test_watch_intake.py::test_marked_derivative_is_never_snapshotted[modu.synthetic] |
| P09 | `backend/api/v2/original_input.py:44` | 화질 개선 이미지를 원본으로 받음 | 잡힘 | test_v2_model_kinds.py::test_marked_image_cannot_enter_label_exchange_or_inspection[modu.enhanced-derived_image] |
| P10 | `backend/api/v2/legacy_inputs.py:111` | 읽을 수 없는 입력으로 학습한 모델을 쓸 수 있음 | 잡힘 | test_legacy_model_inputs.py::test_held_inputs_follow_the_sealed_sources_and_warm_start_chain[detection] |
| P11 | `backend/api/v2/legacy_inputs.py:137` | 경계 하나 어긋남: 읽을 수 없는 사진이 한 장이면 학습을 막지 않음 | 살아남음 | 새 시험 `test_a_single_unreadable_legacy_photo_stops_training` |
| P12 | `backend/api/v2/legacy_inputs.py:78` | 막힌 모델에서 이어 학습한 모델을 막지 않음 | 잡힘 | test_legacy_model_inputs.py::test_held_inputs_follow_the_sealed_sources_and_warm_start_chain[classification] |
| P13 | `backend/api/v2/legacy_inputs.py:150` | 읽을 수 없는 사진에 이름표를 달 수 있음 | 잡힘 | test_photo_input_safety.py::test_legacy_training_photos_must_be_excluded_or_converted_before_training[anomaly] |
| RC01 | `backend/api/v2/review_claims.py:107` | 첫 검토자가 두 번째 의견을 낼 수 있음 | 잡힘 | test_day_one_calibration.py::test_fitting_requires_a_second_person_on_the_latest_revision[watch] |
| RC02 | `backend/api/v2/review_claims.py:112` | 다른 판정에 대한 동의를 셈 | 잡힘 | test_day_one_calibration.py::test_fitting_requires_a_second_person_on_the_latest_revision[watch] |
| RC03 | `backend/api/v2/review_claims.py:117` | 확정보다 오래된 의견을 셈 | 잡힘 | test_day_one_calibration.py::test_fitting_requires_a_second_person_on_the_latest_revision[watch] |
| RC04 | `backend/api/v2/review_claims.py:139` | 짝이 없는 두 번째 의견을 셈 | 잡힘 | test_review_claims.py::test_pending_second_checks_sample_current_confirmations_without_loading_photos |
| RC05 | `backend/api/v2/review_claims.py:111` | 다른 사진에 대한 의견을 셈 | 살아남음 | 다른 방어: 의견 키에 검사·사진 번호가 들어 있어 키 비교에서 걸림 → 13차: 잡힘 `test_a_second_opinion_recorded_for_another_photo_does_not_count` |
| RC06 | `backend/api/v2/review_claims.py:97` | 재검 배정이 만료되지 않음 | 잡힘 | test_review_claims.py::test_takeover_permissions_audit_and_expiry |
| RC07 | `backend/api/v2/review_claims.py:80` | 넘겨받기 지킴을 무시 | 잡힘 | test_review_claims.py::test_reassignment_rejects_stale_owner_or_claim_time_without_forging_audit |
| T01 | `backend/api/v2/routes.py:2934` | 현장 정책 없는 분류가 합격 | 잡힘 | test_api_v2.py::test_predict_holds_a_normal_top_label_without_prospective_evidence |
| T02 | `backend/api/v2/routes.py:2932` | 운영이 더 엄격한 실효 기준값 대신 학습 기준값을 씀 | 잡힘 | test_day_one_routing.py::test_classification_report_and_inspection_agree_photo_by_photo[0.9998] |
| T03 | `backend/api/v2/routes.py:2897` | 위치 근거 없이 빈 검출이 합격 | 살아남음 | 새 시험 `test_an_empty_detection_is_held_while_localization_evidence_is_unverified` |
| T04 | `backend/api/v2/routes.py:2891` | 상자 수 초과를 보류하지 않음 | 살아남음 | 안전 방향: 상자를 점수 내림차순으로 잘라 남은 상자가 모두 바닥값 이상이므로 재검 또는 불합격 → 13차: 잡힘 `test_a_detection_result_cut_at_the_box_limit_goes_to_a_person` |
| T05 | `backend/api/v2/routes.py:2837` | 정상 이름표가 필요한데 예측이 합격 | 잡힘 | test_normal_label_upgrade.py::test_unresolved_role_stops_line_and_never_inherits_a_pass_until_chosen[labels0] |
| T06 | `backend/api/v2/routes.py:2841` | 학습형 화질 개선을 거친 결과가 자동 합격 | 줄 기록 밖 | 새 시험 `test_a_photo_scored_after_a_learned_enhancement_never_passes_automatically` |

### 부록 B: 기존 시험이 잡지 못한 변이의 정확한 고장

`⏎`는 줄바꿈입니다. 들여쓰기는 원래 코드와 같게 둡니다.

| id | 위치 | 원래 코드 | 바꾼 코드 |
|---|---|---|---|
| V11 | `backend/api/v2/verdict.py:105` | `if truth not in normal and predicted in normal and score >= default]` | `if truth not in normal and predicted in normal and score > default]` |
| V12 | `backend/api/v2/verdict.py:128` | `upper = 1 - .05 ** (1/n) if n and not evidence["missed"] else None` | `upper = 1 - .05 ** (1/n) if n else None` |
| V14 | `backend/api/v2/verdict.py:143` | `missed = sum(score == 0 or score < floor for score in scores)` | `missed = sum(score < floor - .05 for score in scores)` |
| S04 | `backend/api/v2/sequential_gate.py:22` | `return max(0, catches - (defects - misses))` | `return max(0, catches - defects)` |
| C03 | `backend/api/v2/classification_gate.py:88` | `for group in failed_groups: ⏎ defects.pop(group, None)` | `pass` |
| C04 | `backend/api/v2/classification_gate.py:97` | `reason = "miss_bound_exceeded" if bound is None or bound > target else None` | `reason = "miss_bound_exceeded" if bound is not None and bound > target else None` |
| C05 | `backend/api/v2/classification_gate.py:61` | `same_role = gate.get("normalClass") in normal and len(normal) == 1` | `same_role = gate.get("normalClass") in normal` |
| F04 | `backend/api/v2/field_evidence.py:296` | `if config.get("designationMismatch"): ⏎ reason = "model_not_designated"` | `if False: ⏎ reason = "model_not_designated"` |
| F05 | `backend/api/v2/field_evidence.py:306` | `authorized = (reason in ("miss_bound_exceeded", "scratch_initialization") or legacy_reason) and override.get("enabled") and all( ⏎ override.get(k) == v for k, v in signature.items())` | `authorized = (reason in ("miss_bound_exceeded", "scratch_initialization") or legacy_reason) and override.get("enabled")` |
| F09 | `backend/api/v2/field_evidence.py:206` | `if not misses or source.get("unmeasuredPassMiss") or not source.get("auditMissed"):` | `if not misses or source.get("unmeasuredPassMiss"):` |
| F15 | `backend/api/v2/field_evidence.py:468` | `if config.get("reentryAt") and received_at < config["reentryAt"]: ⏎ stream = "held"` | `pass` |
| F16 | `backend/api/v2/field_evidence.py:478` | `excluded \|= config.get("designationMismatch", False)` | `pass` |
| F18 | `backend/api/v2/field_evidence.py:482` | `automaticPass=bool(would_pass and stream == "unsampled" and not gate["reviewAllNormal"])` | `automaticPass=bool(would_pass and stream == "unsampled")` |
| F21 | `backend/api/v2/field_evidence.py:152` | `managerException=exception if state.get("activeModelId") == exception.get("modelId") == model and exception.get("enabled") else None` | `managerException=exception if state.get("activeModelId") == exception.get("modelId") == model else None` |
| F23 | `backend/api/v2/field_evidence.py:395` | `and not result.get("truncated") and all(valid_score(r.get("confidence")) for r in regions))` | `and all(valid_score(r.get("confidence")) for r in regions))` |
| F24 | `backend/api/v2/field_evidence.py:396` | `if spec["task"] == "classification" and result.get("prediction") not in spec["classes"]: ⏎ return False` | `pass` |
| F29 | `backend/api/v2/field_evidence.py:729` | `if defective and not missed and "unsampled" not in streams:` | `if defective and not missed:` |
| F33 | `backend/api/v2/field_evidence.py:284` | `if (not config.get("dense") and config["goodOnly"] and config["mode"] == "pass_while_unverified" ⏎ and not field["observedPassMiss"]):` | `if (not config.get("dense") and config["goodOnly"] and config["mode"] == "pass_while_unverified"):` |
| F35 | `backend/api/v2/field_evidence.py:471` | `if rejected and not would_pass and gate["reviewAllNormal"]:` | `if rejected and gate["reviewAllNormal"]:` |
| D05 | `backend/api/v2/designation.py:936` | `if exception.get("modelId") == model_id and exception.get("enabled") and isinstance(reason, str) and reason.strip():` | `if exception.get("modelId") == model_id and exception.get("enabled"):` |
| D06 | `backend/api/v2/designation.py:938` | `elif override.get("modelId") == model_id and override.get("enabled"):` | `elif override.get("enabled"):` |
| D10 | `backend/api/v2/designation.py:409` | `if any(r.get("score") is None and r.get("label") == "defect" for r in rows): ⏎ return None` | `pass` |
| D12 | `backend/api/v2/designation.py:879` | `if has_test_defect and test is None: ⏎ return None` | `pass` |
| D14 | `backend/api/v2/designation.py:713` | `if active_model(project, fresh) != current: ⏎ raise changed` | `pass` |
| D20 | `backend/api/v2/designation.py:1120` | `if criterion["rule"] == "held" and not field_held:` | `if False:` |
| D22 | `backend/api/v2/designation.py:348` | `if type(defects) is not int or defects <= 0 or type(missed) is not int or not 0 <= missed <= defects:` | `if type(defects) is not int or defects <= 0 or type(missed) is not int:` |
| I01 | `backend/api/v2/inspection.py:602` | `if current != override: ⏎ result.update(verdict="REVIEW", reason="automatic_pass_override_revoked")` | `pass` |
| I02 | `backend/api/v2/inspection.py:678` | `if (field_config or reentry is not None) and not result.get("fieldAssignment") and result.get("verdict") == "OK":` | `if False:` |
| I03 | `backend/api/v2/inspection.py:680` | `if (current_state.get("activeModelId") and current_state["activeModelId"] != recipe["modelId"] ⏎ and not recipe.get("trial") and result.get("verdict") == "OK"):` | `if False:` |
| I06 | `backend/api/v2/inspection.py:693` | `if recipe.get("trial") and result.get("verdict") == "OK":` | `if False:` |
| I17 | `backend/api/v2/inspection.py:1241` | `if item["decision"] != "NG": ⏎ item.update(decision=None, reviewer=None, reviewedAt=None)` | `pass` |
| I20 | `backend/api/v2/inspection.py:257` | `return (model, revision) != (recipe["modelId"], admitted)` | `return model != recipe["modelId"]` |
| I23 | `backend/api/v2/inspection.py:649` | `and not failed(result) and field_evidence.score_valid(result, recipe)):` | `and not failed(result)):` |
| E08 | `backend/api/v2/inspection_evidence.py:59` | `fingerprint=digest([context, fields]) if runtime else None,` | `fingerprint=digest([context, fields]),` |
| E10 | `backend/api/v2/inspection_evidence.py:54` | `context = [pixels, spec["modelId"], runtime, spec["policyState"], spec["policy"], spec["mode"], spec["classes"]]` | `context = [pixels, spec["modelId"], runtime, spec["policy"], spec["mode"], spec["classes"]]` |
| E11 | `backend/api/v2/inspection_evidence.py:100` | `old = remaining.pop(region["evidenceHash"], None) if usable else None` | `old = remaining.pop(region["evidenceHash"], None)` |
| E12 | `backend/api/v2/inspection_evidence.py:31` | `if not any(path.suffix != ".json" for path in models) or any(path.is_symlink() for path in models): ⏎ return None` | `if not any(path.suffix != ".json" for path in models): ⏎ return None` |
| R01 | `backend/api/v2/inspection_region.py:454` | `if record and record.get("ruleRevision", 0) != state.get("passRuleRevision", 0): ⏎ return None` | `pass` |
| R03 | `backend/api/v2/inspection_region.py:477` | `if digest_of(frozen) != digest_of(current_state.get(KEY)): ⏎ return True` | `if digest_of(frozen) != digest_of(current_state.get(KEY)): ⏎ return False` |
| R07 | `backend/api/v2/inspection_region.py:330` | `if row.get("missed") is not missed: ⏎ return False` | `pass` |
| R08 | `backend/api/v2/inspection_region.py:334` | `return answers is None or (seen == answers.ids and misses == metrics["missed"])` | `return answers is None or seen == answers.ids` |
| R11 | `backend/api/v2/inspection_region.py:434` | `field_evidence.check_release(project, model_id, state)` | `pass` |
| DR01 | `backend/api/v2/drift.py:132` | `passes = [r for r in reviewed if r["modelVerdict"] == "OK"]` | `passes = [r for r in reviewed if r["modelVerdict"] in ("OK", "REVIEW")]` |
| DR02 | `backend/api/v2/drift.py:146` | `if value is not None and value > threshold:` | `if value is not None and value > threshold * 1.5:` |
| DR03 | `backend/api/v2/drift.py:155` | `relative = abs(avg-ref)/max(abs(ref), 1) if` | `relative = (avg-ref)/max(abs(ref), 1) if` |
| DR04 | `backend/api/v2/drift.py:158` | `status = ("alert" if alerts else "unknown" if review_rate is None or pass_fail_rate is None` | `status = ("alert" if alerts else "unknown" if review_rate is None` |
| DR08 | `backend/api/v2/drift.py:133` | `pass_fail = [r for r in passes if r["humanVerdict"] == "NG"]` | `pass_fail = [r for r in passes if r["humanVerdict"] == "NG" and r.get("score") is not None]` |
| DR09 | `backend/api/v2/drift.py:247` | `if model != routes.active_model(project,state): ⏎ return` | `if False: ⏎ return` |
| K01 | `backend/api/v2/calibration.py:302` | `escaped = [r["score"] for r in rows if r["truth"] == "NG" and r["normal"] and r["score"] >= current]` | `escaped = [r["score"] for r in rows if r["truth"] == "NG" and r["normal"] and r["score"] > current]` |
| K06 | `backend/api/v2/calibration.py:699` | `if state.get("activeModelId") != model_id: ⏎ return dict(out, unavailableReason="not_designated", ready=False)` | `pass` |
| K08 | `backend/api/v2/calibration.py:167` | `if item.get("sorting") or assignment.get("excluded") or not isinstance(prediction, str)` | `if item.get("sorting") or not isinstance(prediction, str)` |
| LI01 | `backend/api/v2/line_inference.py:195` | `if facts.get("automaticPassSuspended") is not False or` | `if facts.get("automaticPassSuspended") is True or` |
| LI02 | `backend/api/v2/line_inference.py:195` | `or state.get("autoOkOverride") != store.read_state(project).get("autoOkOverride"):` | `:` |
| LI03 | `backend/api/v2/line_inference.py:211` | `if details["needsReview"]: ⏎ verdict, reason = "REVIEW", "changed_evidence"` | `if False: ⏎ pass` |
| LI04 | `backend/api/v2/line_inference.py:293` | `elif (config or reentry is not None) and item["verdict"] == "합격" and not item.get("decisionSourceRun"):` | `elif False:` |
| LI11 | `backend/api/v2/line_inference.py:416` | `designation.require_designated(project, replay["modelId"], "line")` | `pass` |
| LI13 | `backend/api/v2/line_inference.py:513` | `if claim.get("owner") not in (None, inspection.actor(request)): ⏎ raise` | `if False: ⏎ raise` |
| LI16 | `backend/api/v2/line_inference.py:286` | `if field_evidence.requires_new_review(assignment) or routed.get("reason") == "reject_sample":` | `if routed.get("reason") == "reject_sample":` |
| LI17 | `backend/api/v2/line_inference.py:260` | `crossed = bool(admission and inspection.watch_designation(state) != admission)` | `crossed = False` |
| P01 | `backend/api/v2/photo_format.py:33` | `if image.mode in ("I", "F") or image.mode.startswith("I;"):` | `if image.mode in ("I", "F"):` |
| P02 | `backend/api/v2/photo_format.py:38` | `if any(depth > 8 for depth in` | `if any(depth > 16 for depth in` |
| P05 | `backend/api/v2/photo_format.py:10` | `if not isinstance(entries, list) or len(entries) < 2 or len(entries) != image.n_frames:` | `if not isinstance(entries, list) or len(entries) < 2:` |
| P11 | `backend/api/v2/legacy_inputs.py:137` | `def training_guard(count): ⏎ if count:` | `def training_guard(count): ⏎ if count > 1:` |
| RC05 | `backend/api/v2/review_claims.py:111` | `or check.get("run") != jid or check.get("photoId") != str(row["pid"])` | `or check.get("run") != jid` |
| T03 | `backend/api/v2/routes.py:2897` | `if gate["reviewAllNormal"]: ⏎ verdict, reason = "REVIEW", "unverified_empty_detection"` | `if False: ⏎ verdict, reason = "REVIEW", "unverified_empty_detection"` |
| T04 | `backend/api/v2/routes.py:2891` | `verdict = "REVIEW" if truncated else detection_verdict(boxes, threshold)` | `verdict = detection_verdict(boxes, threshold)` |
| T06 | `backend/api/v2/routes.py:2841` | `if spec["method"] in LEARNED: ⏎ result.update(verdict="REVIEW", reason="learned_enhancement_requires_review")` | `pass` |

### 부록 C: 기존 시험이 놓친 변이 67개의 최종 결과 (13차)

"이전 차수"는 이 보고서 앞부분의 분류이고, "잡은 새 시험"은 `backend/tests/test_crosscheck_mutation_2026_12_17.py`의 시험입니다. "이번 서버 재확인"은 순서를 고정하고 그 변이를 위해 쓴 시험만 돌린 결과입니다. 합계는 잡힘 65개, 살아남음 2개(동등)입니다.

| id | 위치 | 넣은 고장 | 이전 차수 | 잡은 새 시험 | 이번 서버 재확인 |
|---|---|---|---|---|---|
| V11 | `backend/api/v2/verdict.py:105` | 경계 하나 어긋남: 기본 기준값과 정확히 같은 거짓 합격을 세지 않음 | 새 시험으로 잡음 | `test_a_false_pass_scored_exactly_at_the_default_cutoff_raises_the_cutoff` | 잡힘 |
| V12 | `backend/api/v2/verdict.py:128` | 놓친 불량이 있는데 놓침 0의 상한을 보고 | 동등·다른 방어·안전 방향 | 없음 | 살아남음(동등: 고른 기준값은 정의상 놓친 불량을 남기지 않아 결과가 같음) |
| V14 | `backend/api/v2/verdict.py:143` | 검출 합격 근거가 바닥값 근처의 놓침을 덜 셈 | 새 시험으로 잡음 | `test_detection_box_exactly_at_the_review_floor_goes_to_review` | 잡힘 |
| S04 | `backend/api/v2/sequential_gate.py:22` | 추가로 필요한 불량 수를 셀 때 놓침을 잡은 것으로 셈 | 새 시험으로 잡음 | `test_sequential_extra_defects_needed_reach_the_target_exactly` | 잡힘 |
| C03 | `backend/api/v2/classification_gate.py:88` | 예측에 실패한 묶음을 잡은 불량으로 셈 | 새 시험으로 잡음 | `test_a_defect_group_with_a_failed_prediction_is_not_counted_as_caught` | 잡힘 |
| C04 | `backend/api/v2/classification_gate.py:97` | 독립 불량이 없을 때 자동 합격을 엶 | 새 시험으로 잡음 | `test_no_independent_defect_group_keeps_automatic_pass_closed` | 잡힘 |
| C05 | `backend/api/v2/classification_gate.py:61` | 정상 이름표가 둘인데 학습 기준값을 그대로 씀 | 새 시험으로 잡음 | `test_a_second_normal_class_withholds_the_binary_training_cutoff` | 잡힘 |
| F04 | `backend/api/v2/field_evidence.py:296` | 지정되지 않은 모델이 합격시킬 수 있음 | 새 시험으로 잡음 | `test_field_evidence_of_a_model_that_is_no_longer_designated_never_authorizes_a_pass` | 잡힘 |
| F05 | `backend/api/v2/field_evidence.py:306` | 예외가 근거 서명과 상관없이 허가 | 새 시험으로 잡음 | `test_an_override_authorizes_only_the_exact_evidence_it_was_given_for` | 잡힘 |
| F09 | `backend/api/v2/field_evidence.py:206` | 표본 밖 놓침을 순차 검정 상한으로 풀 수 있음 | 새 시험으로 잡음 | `test_a_miss_outside_the_audit_sample_cannot_be_outgrown_by_later_catches` | 잡힘 |
| F15 | `backend/api/v2/field_evidence.py:468` | 재지정 전에 받은 사진을 새 표본에 셈 | 새 시험으로 잡음 | `test_a_photo_received_before_redesignation_is_held_even_when_the_new_period_is_open` | 잡힘 |
| F16 | `backend/api/v2/field_evidence.py:478` | 지정되지 않은 모델의 근거를 셈 | 새 시험으로 잡음 | `test_photos_scored_by_a_model_that_is_not_designated_never_count_as_its_field_evidence` | 잡힘 |
| F18 | `backend/api/v2/field_evidence.py:482` | 보류된 사진을 자동 합격으로 기록 | 동등·다른 방어·안전 방향 | `test_a_photo_assigned_while_automatic_pass_is_stopped_is_never_recorded_as_an_automatic_pass` | 잡힘 |
| F21 | `backend/api/v2/field_evidence.py:152` | 끈 관리자 예외가 계속 적용 | 새 시험으로 잡음 | `test_a_withdrawn_manager_exception_no_longer_releases_automatic_pass` | 잡힘 |
| F23 | `backend/api/v2/field_evidence.py:395` | 잘린 검출을 유효한 현장 근거로 셈 | 새 시험으로 잡음 | `test_truncated_or_unknown_class_results_are_not_valid_field_scores` | 잡힘 |
| F24 | `backend/api/v2/field_evidence.py:396` | 모르는 분류 결과를 유효한 현장 점수로 셈 | 새 시험으로 잡음 | `test_truncated_or_unknown_class_results_are_not_valid_field_scores` | 잡힘 |
| F29 | `backend/api/v2/field_evidence.py:729` | 표본 밖 불량 확인을 잡은 불량으로 셈 | 새 시험으로 잡음 | `test_a_part_that_also_passed_unsampled_is_not_counted_as_a_caught_defect` | 잡힘 |
| F33 | `backend/api/v2/field_evidence.py:284` | 양품만 쓰는 시작 방식에서 놓침이 관찰된 뒤에도 합격을 유지 | 동등·다른 방어·안전 방향 | 없음 | 살아남음(동등: 관찰된 놓침이 있으면 `stop_reason`이 중지하거나 상한이 목표 이하일 때만 풀리고, 그때는 `verified`도 참이라 최종 사유가 같음) |
| F35 | `backend/api/v2/field_evidence.py:471` | 합격할 사진을 불합격 흐름에 넣을 수 있음 | 동등·다른 방어·안전 방향 | `test_a_pass_candidate_is_never_put_in_the_reject_stream` | 잡힘 |
| D05 | `backend/api/v2/designation.py:936` | 서면 사유 없는 관리자 예외로 엶 | 새 시험으로 잡음 | `test_manager_exception_needs_a_written_reason_and_an_override_needs_this_model` | 잡힘 |
| D06 | `backend/api/v2/designation.py:938` | 다른 모델에 준 예외가 이 모델을 엶 | 새 시험으로 잡음 | `test_manager_exception_needs_a_written_reason_and_an_override_needs_this_model` | 잡힘 |
| D10 | `backend/api/v2/designation.py:409` | 점수 없는 이상 탐지 불량을 말없이 뺌 | 새 시험으로 잡음 | `test_an_unscored_anomaly_defect_makes_the_stored_evaluation_unknown` | 잡힘 |
| D12 | `backend/api/v2/designation.py:879` | 측정하지 않은 시험용 불량을 무시 | 새 시험으로 잡음 | `test_an_unmeasured_held_out_defect_keeps_the_stored_evaluation_unknown` | 잡힘 |
| D14 | `backend/api/v2/designation.py:713` | 지정 쓰기가 운영 모델 판 번호 확인을 건너뜀 | 새 시험으로 잡음 | `test_designation_refuses_when_the_operating_model_changes_during_its_preview` | 잡힘 |
| D20 | `backend/api/v2/designation.py:1120` | 합격 기준이 보류인데 현장 정책을 열림으로 보임 | 새 시험으로 잡음 | `test_the_operating_evidence_view_reports_a_held_pass_criterion_as_held` | 잡힘 |
| D22 | `backend/api/v2/designation.py:348` | 잘못된(음수) 놓친 수를 받음 | 동등·다른 방어·안전 방향 | `test_stored_miss_counts_outside_zero_to_the_defect_count_are_not_evaluation_facts` | 잡힘 |
| I01 | `backend/api/v2/inspection.py:602` | 검사 중 철회된 예외로 계속 합격 | 새 시험으로 잡음 | `test_an_override_revoked_while_a_run_is_scoring_holds_the_pass` | 잡힘 |
| I02 | `backend/api/v2/inspection.py:678` | 현장 배정 없는 합격이 그대로 합격 | 새 시험으로 잡음 | `test_a_pass_during_the_reentry_period_is_held_even_without_a_field_policy` | 잡힘 |
| I03 | `backend/api/v2/inspection.py:680` | 검사 중 지정되지 않은 모델이 합격시킴 | 동등·다른 방어·안전 방향 | `test_a_photo_held_because_another_model_was_designated_carries_no_pass_criterion` | 잡힘 |
| I06 | `backend/api/v2/inspection.py:693` | 시험 실행이 사진을 합격시킴 | 새 시험으로 잡음 | `test_a_trial_run_never_passes_a_photo` | 잡힘 |
| I17 | `backend/api/v2/inspection.py:1241` | 처리하지 못한 사진의 옛 합격 확정을 합격으로 보임 | 새 시험으로 잡음 | `test_a_failed_photo_is_never_emitted_with_an_old_pass_decision` | 잡힘 |
| I20 | `backend/api/v2/inspection.py:257` | A→B→A 재지정을 감지하지 못함 | 새 시험으로 잡음 | `test_redesignating_the_same_model_during_a_run_counts_as_a_designation_change` | 잡힘 |
| I23 | `backend/api/v2/inspection.py:649` | 무효 점수가 현장 근거에 들어감 | 새 시험으로 잡음 | `test_a_folder_pass_whose_score_cannot_count_as_field_evidence_is_held_under_a_field_rule` | 잡힘 |
| E08 | `backend/api/v2/inspection_evidence.py:59` | 모델 실행 정보 없이 지문을 만듦 | 새 시험으로 잡음 | `test_carry_evidence_needs_a_runtime_identity_and_covers_the_policy_state` | 잡힘 |
| E10 | `backend/api/v2/inspection_evidence.py:54` | 정책 상태(기준값, 영역)가 지문에 들어가지 않음 | 새 시험으로 잡음 | `test_carry_evidence_needs_a_runtime_identity_and_covers_the_policy_state` | 잡힘 |
| E11 | `backend/api/v2/inspection_evidence.py:100` | 영역 판정을 시험 실행과 운영 검사 사이에 이월 | 새 시험으로 잡음 | `test_region_decisions_from_a_trial_run_are_not_carried_into_an_operating_inspection` | 잡힘 |
| E12 | `backend/api/v2/inspection_evidence.py:31` | 심볼릭 링크 모델 파일을 믿음 | 새 시험으로 잡음 | `test_a_symlinked_model_file_has_no_runtime_identity` | 잡힘 |
| R01 | `backend/api/v2/inspection_region.py:454` | 이전 합격 규칙에 준 승인을 인정 | 새 시험으로 잡음 | `test_an_approval_given_under_an_earlier_pass_rule_no_longer_releases_automatic_pass` | 잡힘 |
| R03 | `backend/api/v2/inspection_region.py:477` | 다른 영역으로 받은 사진이 합격 | 새 시험으로 잡음 | `test_a_run_admitted_under_another_inspection_region_is_held` | 잡힘 |
| R07 | `backend/api/v2/inspection_region.py:330` | 저장된 사진별 놓침 표시를 대조하지 않음 | 새 시험으로 잡음 | `test_a_region_reevaluation_must_agree_with_the_frozen_answers_on_every_miss` | 잡힘 |
| R08 | `backend/api/v2/inspection_region.py:334` | 놓침 합계를 대조하지 않음 | 새 시험으로 잡음 | `test_a_region_reevaluation_must_agree_with_the_frozen_answers_on_every_miss` | 잡힘 |
| R11 | `backend/api/v2/inspection_region.py:434` | 현장 중지 중에 예외를 허용 | 새 시험으로 잡음 | `test_relaxing_the_criterion_is_refused_while_the_model_is_stopped` | 잡힘 |
| DR01 | `backend/api/v2/drift.py:132` | 합격→불합격 비율의 분모에 재검 사진이 섞임(놓침이 가려짐) | 새 시험으로 잡음 | `test_drift_pass_to_fail_rate_counts_only_model_passes_and_keeps_unscored_misses` | 잡힘 |
| DR02 | `backend/api/v2/drift.py:146` | 변화 감지 경보가 한도의 1.5배에서만 울림 | 새 시험으로 잡음 | `test_drift_alerts_just_above_the_limit_and_for_inputs_that_drift_downwards` | 잡힘 |
| DR03 | `backend/api/v2/drift.py:155` | 입력이 어두워지거나 흐려지는 쪽 변화는 경보하지 않음 | 새 시험으로 잡음 | `test_drift_alerts_just_above_the_limit_and_for_inputs_that_drift_downwards` | 잡힘 |
| DR04 | `backend/api/v2/drift.py:158` | 확인된 합격이 없는 날을 한도 안으로 보임 | 새 시험으로 잡음 | `test_drift_day_without_reviewed_passes_is_unknown_and_limits_stay_within_range` | 잡힘 |
| DR08 | `backend/api/v2/drift.py:133` | 점수 없는 합격→불합격 놓침을 뺌 | 새 시험으로 잡음 | `test_drift_pass_to_fail_rate_counts_only_model_passes_and_keeps_unscored_misses` | 잡힘 |
| DR09 | `backend/api/v2/drift.py:247` | 운영 모델이 아닌 모델에 변화 감지 경보 | 시험 없이 남김 | `test_drift_alerts_are_sent_only_for_the_operating_model` | 잡힘 |
| K01 | `backend/api/v2/calibration.py:302` | 경계 하나 어긋남: 합격 기준값과 정확히 같은 불량이 기준값을 올리지 않음 | 새 시험으로 잡음 | `test_a_confirmed_defect_scored_exactly_at_the_pass_cutoff_raises_it` | 잡힘 |
| K06 | `backend/api/v2/calibration.py:699` | 지정되지 않은 모델에 보정을 제안 | 시험 없이 남김 | `test_calibration_for_a_model_that_is_not_operating_is_never_ready_to_apply` | 잡힘 |
| K08 | `backend/api/v2/calibration.py:167` | 학습 사진을 확인 건수에 셈 | 새 시험으로 잡음 | `test_a_photo_the_model_was_trained_or_evaluated_on_is_not_a_calibration_confirmation` | 잡힘 |
| LI01 | `backend/api/v2/line_inference.py:195` | 중지 표시가 없으면 열림으로 취급 | 새 시험으로 잡음 | `test_a_line_pass_is_held_when_the_policy_does_not_say_automatic_pass_is_open` | 잡힘 |
| LI02 | `backend/api/v2/line_inference.py:195` | 라인에서 철회된 예외로 계속 합격 | 새 시험으로 잡음 | `test_a_line_pass_is_held_when_the_override_is_revoked_while_scoring` | 잡힘 |
| LI03 | `backend/api/v2/line_inference.py:211` | 근거가 바뀐 라인 사진을 보류하지 않음 | 새 시험으로 잡음 | `test_a_line_photo_a_person_rejected_is_never_passed_when_its_evidence_changed` | 잡힘 |
| LI04 | `backend/api/v2/line_inference.py:293` | 현장 배정 없는 라인 합격 | 새 시험으로 잡음 | `test_a_line_pass_whose_score_cannot_count_as_field_evidence_is_held_under_a_field_rule` | 잡힘 |
| LI11 | `backend/api/v2/line_inference.py:416` | 지정이 풀린 모델의 옛 합격을 돌려줌 | 새 시험으로 잡음 | `test_a_replayed_line_pass_of_a_model_no_longer_designated_is_refused` | 잡힘 |
| LI13 | `backend/api/v2/line_inference.py:513` | 라인 확정이 다른 검토자의 배정을 무시 | 시험 없이 남김 | `test_a_line_recheck_claimed_while_a_confirmation_waits_cannot_be_confirmed_over_the_claimant` | 잡힘 |
| LI16 | `backend/api/v2/line_inference.py:286` | 라인 표본 사진이 이월 판정을 유지 | 새 시험으로 잡음 | `test_a_line_audit_sample_is_reviewed_even_when_an_earlier_decision_exists` | 잡힘 |
| LI17 | `backend/api/v2/line_inference.py:260` | 라인 요청 중 지정 변경을 감지하지 못함 | 새 시험으로 잡음 | `test_a_line_photo_scored_across_a_redesignation_of_the_same_model_goes_to_a_person` | 잡힘 |
| P01 | `backend/api/v2/photo_format.py:33` | 16비트 회색조(I;16)를 받음 | 동등·다른 방어·안전 방향 | `test_any_sixteen_bit_grey_image_is_refused_by_its_mode_alone` | 잡힘 |
| P02 | `backend/api/v2/photo_format.py:38` | 16비트 컬러 TIFF를 받음 | 새 시험으로 잡음 | `test_a_sixteen_bit_colour_tiff_is_refused_before_it_is_read_as_eight_bit_rgb` | 잡힘 |
| P05 | `backend/api/v2/photo_format.py:10` | 추가 프레임이 든 MPO를 받음 | 새 시험으로 잡음 | `test_a_camera_preview_file_with_an_unlisted_extra_frame_is_not_one_photo` | 잡힘 |
| P11 | `backend/api/v2/legacy_inputs.py:137` | 경계 하나 어긋남: 읽을 수 없는 사진이 한 장이면 학습을 막지 않음 | 새 시험으로 잡음 | `test_a_single_unreadable_legacy_photo_stops_training` | 잡힘 |
| RC05 | `backend/api/v2/review_claims.py:111` | 다른 사진에 대한 의견을 셈 | 동등·다른 방어·안전 방향 | `test_a_second_opinion_recorded_for_another_photo_does_not_count` | 잡힘 |
| T03 | `backend/api/v2/routes.py:2897` | 위치 근거 없이 빈 검출이 합격 | 새 시험으로 잡음 | `test_an_empty_detection_is_held_while_localization_evidence_is_unverified` | 잡힘 |
| T04 | `backend/api/v2/routes.py:2891` | 상자 수 초과를 보류하지 않음 | 동등·다른 방어·안전 방향 | `test_a_detection_result_cut_at_the_box_limit_goes_to_a_person` | 잡힘 |
| T06 | `backend/api/v2/routes.py:2841` | 학습형 화질 개선을 거친 결과가 자동 합격 | 새 시험으로 잡음 | `test_a_photo_scored_after_a_learned_enhancement_never_passes_automatically` | 잡힘 |
