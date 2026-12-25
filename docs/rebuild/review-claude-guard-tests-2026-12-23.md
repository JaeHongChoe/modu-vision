# 검토 화면 보호 가지에서 바꾼 시험 · 2026-12-23

`docs/rebuild/review-claude-guard-2026-12-22.md`의 10절에 적은 결정으로 바뀐 백엔드 시험과 줄 번호입니다. 앞 열은 바꾸기 전 커밋, 뒤 열은 바꾼 뒤 커밋의 줄입니다. 준비 도우미가 바뀐 경우도 적었습니다.

## 1. 판정과 수는 모두에게 같다는 결정(10절 5, 6)

### `backend/tests/first_said.py`

- 지키던 것: 새 도우미입니다.
- 지금: 두 사람의 응답을 비교해 판정과 수는 같고, 정해진 칸(첫 확인자가 한 말과 기다린다는 표시)만 다른지 확인합니다.

| 시험 또는 도우미 | f48e122cc | 바꾼 뒤 |
|---|---|---|
| `leaves` | 새로 추가 | 32-46 |
| `body` | 새로 추가 | 49-61 |
| `read_all` | 새로 추가 | 64-79 |
| `show_first_opinions` | 새로 추가 | 82-84 |
| `differences` | 새로 추가 | 87-97 |
| `places` | 새로 추가 | 100-101 |
| `only_what_was_said` | 새로 추가 | 104-111 |

### `backend/tests/test_assistant_settings_preview.py`

- 지키던 것: 승인 카드가 설정 이름을 보여 주는지.
- 지금: 같습니다. 설정 이름만 새 이름으로 바꾸었습니다.

| 시험 또는 도우미 | f48e122cc | 바꾼 뒤 |
|---|---|---|
| `check_settings_approval` | 50-153 | 50-153 |

### `backend/tests/test_crosscheck_astra_fix_2026_12_20.py`

- 지키던 것: 다른 사람의 라인 합격이 두 번째 의견으로 저장되는지.
- 지금: 같습니다. 모두에게 같은 기록 번호 1을 보냅니다. 전에는 0이었습니다.

| 시험 또는 도우미 | f48e122cc | 바꾼 뒤 |
|---|---|---|
| `test_line_resend_follows_project_sampling` | 33-73 | 33-74 |

### `backend/tests/test_crosscheck_guard_2026_12_22.py`

- 지키던 것: 다른 검토자의 시험입니다. 첫 의견의 앞뒤 응답이 한 글자도 다르지 않은지.
- 지금: 단언은 그대로이며, 동일 응답이 없어져 실패하는 경우에만 `Part B (C4):` 표시를 붙였습니다. 검사 작업자에게 두 번째 확인 항목이 없으므로 준비 도우미는 사진을 열고 일반 판정을 보냅니다.

| 시험 또는 도우미 | f48e122cc | 바꾼 뒤 |
|---|---|---|
| `waiting_photo` | 52-56 | 58-63 |
| `answer` | 59-61 | 72-76 |
| `test_refusal` | 303-317 | 322-337 |
| `test_role_change` | 336-352 | 356-372 |
| `test_no_body_no_pass` | 355-384 | 375-404 |
| `test_restart_and_same_person` | 387-399 | 407-419 |
| `test_settlement` | 402-432 | 422-452 |
| `test_delivery_clock` | 436-466 | 456-486 |
| `test_wall_clock_jump` | 469-483 | 489-503 |
| `assistant` | 506-549 | 526-569 |
| `test_assistant` | 552-563 | 572-584 |
| `test_other_reads` | 574-589 | 595-607 |
| `test_unchanged_read` | 592-596 | 618-623 |
| `test_withdrawn` | 599-608 | 626-636 |
| `test_withdrawn_metadata` | 611-614 | 639-643 |
| `test_pace_during_assignment` | 617-628 | 646-658 |
| `test_holding_other_blind_checks` | 650-675 | 680-703 |
| `test_retroactive_draw` | 692-706 | 720-734 |
| `test_withdrawn_memo` | 722-732 | 750-761 |
| `identity` | 새로 추가 | 46-49 |
| `take` | 새로 추가 | 66-69 |
| `test_no_total_is_refused_because_something_waits` | 새로 추가 | 610-615 |

### `backend/tests/test_crosscheck_paths.py`

- 지키던 것: 의견이 갈린 판정이 자동 합격을 되살리지 않는지, 두 번째 사람이 다른 계정인지.
- 지금: 같습니다. 두 번째 의견을 사진을 연 뒤의 일반 판정으로 보냅니다.

| 시험 또는 도우미 | f48e122cc | 바꾼 뒤 |
|---|---|---|
| `test_disagreement_with_a_reject_does_not_restore_the_models_automatic_pass` | 635-668 | 635-669 |
| `test_a_line_pass_the_setting_selects_waits_for_a_different_person` | 1120-1161 | 1121-1162 |
| `test_a_line_reject_takes_effect_at_once_and_a_disagreement_waits_for_a_person` | 1164-1210 | 1165-1211 |
| `test_an_assistant_approval_is_that_persons_decision_and_never_the_second_persons` | 1539-1612 | 1540-1613 |

### `backend/tests/test_crosscheck_resultcounts_2026_12_22.py`

- 지키던 것: 대기 중인 첫 의견이 반복 검사, 놓친 불량 수, 삭제한 검사의 요약에서 드러나지 않는지.
- 지금: 합친 가지의 새 시험을 쓰며 한 줄만 다릅니다(검사 작업자에게는 `secondChecks`가 없음). 수는 모든 사람에게 같습니다.

| 시험 또는 도우미 | f48e122cc | 바꾼 뒤 |
|---|---|---|
| `test_blind_repeat` | 97-112 | 97-117 |
| `test_blind_field_miss` | 214-243 | 219-245 |
| `test_blind_archived_summary` | 246-263 | 248-265 |
| `test_raise_during_read` | 327-355 | 329-356 |

### `backend/tests/test_crosscheck_review_guard_2026_12_20.py`

- 지키던 것: 두 번째 사람이 목록, 장수, CSV, 검색에서 첫 판정을 읽지 못하는지.
- 지금: 이름, 의견, 메모가 없는지 확인합니다. 동일 응답을 요구하던 다섯 가지는 단언을 두고 `Part B (C4):` 표시를 붙였습니다.

| 시험 또는 도우미 | f48e122cc | 바꾼 뒤 |
|---|---|---|
| `test_second_reviewer_cannot_read_first_verdict` | 61-93 | 64-96 |
| `test_second_pass_must_dispute_the_first_reject` | 96-104 | 99-107 |
| `test_blind_search_and_aggregate_cannot_reconstruct_the_first_verdict` | 107-122 | 110-127 |
| `test_line_pending_pass_does_not_reveal_first_opinion` | 202-214 | 207-219 |

### `backend/tests/test_crosscheck_verdict_round5_2026_12_22.py`

- 지키던 것: 역할 변경이나 되돌리기로 두 번째 의견을 대신할 수 없는지.
- 지금: 같습니다. 검사 작업자는 일반 판정으로 답합니다.

| 시험 또는 도우미 | f48e122cc | 바꾼 뒤 |
|---|---|---|
| `test_role_change_cannot_supply_second_vote` | 354-368 | 355-370 |
| `test_undo_against_second_check` | 371-396 | 373-397 |

### `backend/tests/test_crosscheck_verdict_round6_2026_12_22.py`

- 지키던 것: 다른 검토자의 시험입니다. 갈린 의견, 되살아난 합격, 기다리는 첫 판정의 노출.
- 지금: 수와 현재 판정은 모두에게 같고 한 말은 없는지 확인합니다. R6-27과 R6-29는 닫혀 표시를 없앴습니다. 재검 목록이 첫 판정에 따라 달라지는 시험은 단언을 두고 `Part B (C4):` 표시를 붙였습니다.

| 시험 또는 도우미 | f48e122cc | 바꾼 뒤 |
|---|---|---|
| `vote` | 52-56 | 53-60 |
| `test_blind_review_count` | 373-381 | 385-395 |
| `test_other_undo_names_the_blind_decision` | 387-400 | 401-414 |
| `test_line_undo_names_the_blind_decision` | 489-503 | 503-517 |
| `test_revival_over_rejection` | 608-639 | 622-655 |
| `test_read_across_raise_and_decision` | 734-760 | 750-776 |
| `test_blind_assignee_with_management_access` | 763-773 | 782-791 |
| `test_queue_order_claims_and_history_under_both_first_votes` | 812-834 | 865-868 |
| `test_line_revision_before_second_opinion` | 854-868 | 891-904 |
| `seen_by_the_second` | 새로 추가 | 375-380 |
| `_under_both_first_votes` | 새로 추가 | 830-858 |
| `test_queue_claims_and_history_tell_nothing_said_under_both_first_votes` | 새로 추가 | 861-862 |

### `backend/tests/test_first_opinion_reader_2026_12_23.py`

- 지키던 것: `test_reader_view_2026_12_23.py`의 새 이름입니다. 한 사람만의 보기를 만드는 규칙이 한곳에 있는지.
- 지금: 누구에게 표시하지 않는지(`access.blind_reader`)와 두 번째 의견마다 남기는 `firstOpinionHidden`을 확인합니다.

| 시험 또는 도우미 | f48e122cc | 바꾼 뒤 |
|---|---|---|
| `test_only_an_account_that_decides_reads_a_waiting_photo_as_an_ordinary_one` | 새로 추가 | 17-25 |
| `given` | 새로 추가 | 28-32 |
| `test_a_second_opinion_given_without_the_first_is_recorded_as_such` | 새로 추가 | 35-40 |
| `own` | 새로 추가 | 43-44 |
| `test_a_second_opinion_that_could_know_the_first_is_not_recorded_as_given_without_it` | 새로 추가 | 47-62 |
| `test_an_answer_before_the_first_opinion_does_not_count_against_it` | 새로 추가 | 65-66 |
| `test_a_shortened_record_of_access_changes_proves_nothing` | 새로 추가 | 69-73 |
| `test_a_percentage_of_an_earlier_version_reads_as_a_check_that_was_on` | 새로 추가 | 76-80 |
| `first_opinion` | 새로 추가 | 83-95 |
| `test_every_reader_reads_the_same_copies_to_put_right` | 새로 추가 | 98-114 |
| `test_a_waiting_pass_is_the_same_recheck_for_everybody_and_only_what_was_said_differs` | 새로 추가 | 117-133 |
| `test_the_ordinary_answer_of_a_hidden_reader_is_the_second_opinion_and_says_so` | 새로 추가 | 136-150 |
| `test_a_page_of_decisions_reads_the_project_state_as_often_as_one_row_does` | 새로 추가 | 153-164 |

### `backend/tests/test_first_opinion_unseen_2026_12_22.py`

- 지키던 것: 첫 의견의 앞뒤에 두 번째 사람의 모든 응답이 같은지.
- 지금: 판정과 수는 읽는 사람과 관계없이 같고, 한 말과 표시만 빠지는지 확인합니다. 되돌리기 거절이 아무것도 남기지 않는지도 봅니다.

| 시험 또는 도우미 | f48e122cc | 바꾼 뒤 |
|---|---|---|
| `leaves` | 31-41 | 삭제 |
| `read_all` | 44-62 | 삭제 |
| `changed` | 65-69 | 삭제 |
| `test_a_first_pass_of_a_line_photo_changes_nothing` | 72-103 | 삭제 |
| `test_a_first_opinion_on_an_inspected_photo_changes_nothing` | 110-132 | 삭제 |
| `test_the_forecast_hides_a_miss_that_waits_for_its_second_person` | 162-186 | 삭제 |
| `test_a_deleted_inspection_keeps_the_first_opinion_hidden` | 189-214 | 삭제 |
| `test_a_first_pass_does_not_drop_the_record_from_a_filtered_search` | 220-232 | 삭제 |
| `test_a_first_pass_does_not_change_whether_a_total_is_given` | 235-244 | 삭제 |
| `test_a_first_pass_does_not_empty_the_reasons` | 247-261 | 삭제 |
| `test_the_number_of_a_line_record_counts_the_decisions_this_person_is_shown` | 264-276 | 삭제 |
| `test_a_project_without_a_two_person_check_keeps_the_plain_count` | 279-291 | 삭제 |
| `test_a_first_pass_of_a_line_photo_reads_as_a_recheck_without_what_was_said` | 새로 추가 | 23-40 |
| `test_a_first_opinion_changes_no_verdict_or_number_by_who_reads` | 새로 추가 | 43-57 |
| `test_nothing_is_left_out_for_who_cannot_decide_second` | 새로 추가 | 60-74 |
| `test_the_forecast_counts_a_miss_at_once_for_every_reader` | 새로 추가 | 99-120 |
| `test_a_deleted_inspection_keeps_one_set_of_counts` | 새로 추가 | 123-138 |
| `test_a_first_pass_is_found_as_a_recheck_and_keeps_a_reason` | 새로 추가 | 144-159 |
| `test_the_number_of_a_line_record_is_the_plain_count_for_everybody` | 새로 추가 | 162-176 |
| `test_taking_back_a_verdict_of_somebody_else_that_waits_is_refused_and_leaves_no_trace` | 새로 추가 | 179-205 |

### `backend/tests/test_inspection_runs.py`

- 지키던 것: 선별 판정에는 두 사람 확인이 붙지 않는지.
- 지금: 같습니다. 기다리는 수를 담당자의 응답에서 읽습니다.

| 시험 또는 도우미 | f48e122cc | 바꾼 뒤 |
|---|---|---|
| `test_second_check_belongs_only_to_the_current_human_sorting_decision` | 348-413 | 348-413 |

### `backend/tests/test_one_verdict_at_every_exit.py`

- 지키던 것: 모든 출구가 같은 판정을 주고 표에 행이 있는지.
- 지금: 같습니다. 이 가지에서 바뀐 출구 이름을 넣었고, 이견을 양품으로 정리하기 전에 사진을 엽니다.

| 시험 또는 도우미 | f48e122cc | 바꾼 뒤 |
|---|---|---|
| `test_the_hold_the_defects_and_the_dispute_are_three_answers` | 1114-1143 | 1114-1145 |
| `test_every_way_out_has_a_row` | 1304-1326 | 1306-1328 |

### `backend/tests/test_open_totals_2026_12_23.py`

- 지키던 것: 보고서와 집계가 기다리는 사진을 읽는 사람마다 미판정으로 세는지.
- 지금: 누가 만들어도 같은 수를 세고 닫히지 않는지, 한 장을 한 번만 세는지 확인합니다.

| 시험 또는 도우미 | f48e122cc | 바꾼 뒤 |
|---|---|---|
| `test_an_inspection_report_counts_a_waiting_photo_as_undecided` | 69-80 | 삭제 |
| `test_a_report_shows_only_the_answers_on_areas_that_the_reader_may_know` | 83-98 | 삭제 |
| `test_a_copy_puts_a_waiting_photo_with_the_ones_to_check` | 101-115 | 삭제 |
| `test_the_field_summary_opens_and_counts_a_waiting_photo_as_undecided` | 125-143 | 삭제 |
| `test_a_photo_that_waits_unseen_is_refused_by_name_for_the_comparison_set` | 146-155 | 156-165 |
| `test_calibration_uses_the_older_confirmation_a_waiting_one_would_replace` | 158-180 | 삭제 |
| `left` | 186-195 | 171-181 |
| `test_the_two_lines_of_what_is_left_add_up_to_the_photos` | 198-214 | 184-200 |
| `test_an_inspector_finds_the_waiting_photos_among_the_re_checks_only` | 217-223 | 203-212 |
| `test_an_inspection_report_counts_the_same_for_every_reader` | 새로 추가 | 71-89 |
| `test_a_report_shows_only_the_answers_on_areas_that_were_the_readers_own` | 새로 추가 | 92-104 |
| `test_a_copy_has_the_folders_everybody_reads` | 새로 추가 | 107-124 |
| `test_the_field_summary_opens_and_counts_the_same_for_every_reader` | 새로 추가 | 134-153 |

### `backend/tests/test_review_astra_walk_2026_12_19.py`

- 지키던 것: 라인이 두 번째 사람의 동의 전에 합격으로 답하지 않는지.
- 지금: 같습니다. 기록 번호만 1입니다.

| 시험 또는 도우미 | f48e122cc | 바꾼 뒤 |
|---|---|---|
| `test_a_line_pass_is_not_answered_before_a_second_person_agrees` | 20-63 | 20-63 |

### `backend/tests/test_review_claude_guard_2026_12_22.py`

- 지키던 것: 두 번째 사람의 모든 조회 응답이 첫 판정과 관계없이 같은지, 집계를 거절하지 않는지.
- 지금: 두 가지 규칙(같은 판정과 수, 한 말만 뺌)을 확인합니다. 도우미와 직접 요청의 합격 거절은 그대로입니다.

| 시험 또는 도우미 | f48e122cc | 바꾼 뒤 |
|---|---|---|
| `test_assistant_cannot_give_the_second_opinion_without_the_photo` | 68-99 | 69-100 |
| `test_a_script_cannot_pass_a_photo_that_was_never_opened` | 127-148 | 128-149 |
| `read_everything` | 230-247 | 삭제 |
| `same_answers` | 250-254 | 삭제 |
| `_first_difference` | 257-262 | 삭제 |
| `test_no_read_route_tells_the_second_person_which_verdict_is_hidden` | 270-282 | 삭제 |
| `test_no_read_route_tells_that_a_miss_was_charged` | 304-319 | 삭제 |
| `test_no_read_route_tells_it_for_a_live_inspection` | 348-371 | 삭제 |
| `test_a_total_does_not_tell_that_a_photo_was_decided_and_is_never_refused` | 389-407 | 삭제 |
| `test_no_read_route_tells_that_a_line_photo_was_passed` | 486-503 | 삭제 |
| `test_a_total_counts_a_waiting_line_pass_as_undecided` | 513-533 | 437-457 |
| `test_the_decision_number_of_a_line_photo_does_not_move_with_a_hidden_pass` | 536-558 | 삭제 |
| `test_no_refusal_tells_that_a_line_photo_was_passed` | 561-592 | 483-517 |
| `first_rejects` | 616-623 | 541-548 |
| `test_second_check_pass_disputes_the_hidden_reject` | 626-634 | 551-559 |
| `test_assistant_pass_does_not_replace_the_hidden_reject` | 658-677 | 583-602 |
| `test_a_miss_is_charged_at_once_and_read_by_everybody` | 새로 추가 | 255-269 |
| `test_a_live_inspection_leaves_out_only_what_was_said` | 새로 추가 | 298-318 |
| `test_a_total_is_the_same_whether_or_not_first_opinions_are_displayed` | 새로 추가 | 336-351 |
| `test_the_decision_number_of_a_line_photo_is_the_stored_count` | 새로 추가 | 460-480 |

### `backend/tests/test_review_guard_carry_2026_12_22.py`

- 지키던 것: 동의한 뒤에만 판정이 다음 검사로 가는지.
- 지금: 같습니다. 두 번째 사람의 답에 기록 번호 1을 보내고, 불합격을 바꿀 때는 `override`를 함께 보냅니다.

| 시험 또는 도우미 | f48e122cc | 바꾼 뒤 |
|---|---|---|
| `test_the_decision_is_carried_once_the_second_person_agreed` | 106-141 | 106-141 |

### `backend/tests/test_review_pace_2026_12_20.py`

- 지키던 것: 표시 시간이 담당자에게만 보이는지.
- 지금: 같습니다. 현재 판정은 두 사람에게 같다는 단언을 넣었습니다.

| 시험 또는 도우미 | f48e122cc | 바꾼 뒤 |
|---|---|---|
| `test_blind_reader_and_manager_get_different_views` | 314-336 | 314-337 |

### `backend/tests/test_review_security_third_rc_guard_1_2026_12_22.py`

- 지키던 것: 보안 검토자의 재현입니다.
- 지금: 단언은 그대로이고 준비 단계만 새 규칙에 맞추었습니다. 예상된 실패 표시도 그대로입니다.

| 시험 또는 도우미 | f48e122cc | 바꾼 뒤 |
|---|---|---|
| `test_taking_back_a_hidden_decision_does_not_tell_what_it_was` | 18-35 | 18-38 |
| `test_the_part_statement_is_answered_alike_whether_or_not_a_pass_waits` | 38-51 | 41-54 |

### `backend/tests/test_review_verdict_fixes_2026_12_18.py`

- 지키던 것: 이어받은 라인 합격이 원본이 바뀌면 거두어지는지.
- 지금: 같습니다. 합격 전에 보관한 사진을 엽니다.

| 시험 또는 도우미 | f48e122cc | 바꾼 뒤 |
|---|---|---|
| `test_a_carried_line_pass_whose_confirmation_was_undone_is_withdrawn_when_its_source_changes` | 774-805 | 775-808 |

### `backend/tests/test_review_verdict_fourth_2026_12_19.py`

- 지키던 것: 되돌리기로 돌아온 합격이 두 번째 확인을 유지하는지.
- 지금: 같습니다.

| 시험 또는 도우미 | f48e122cc | 바꾼 뒤 |
|---|---|---|
| `test_rv4_7_a_pass_an_undo_brings_back_keeps_its_second_person_check` | 233-265 | 233-265 |

### `backend/tests/test_review_verdict_fourth_fixes_2026_12_20.py`

- 지키던 것: 다른 의견을 거두면 사진이 다시 사람을 기다리는지.
- 지금: 같습니다. 검사 작업자에게 일반 재검으로 나오는지와 답이 다른 의견으로 저장되는지를 더 확인합니다.

| 시험 또는 도우미 | f48e122cc | 바꾼 뒤 |
|---|---|---|
| `test_a_second_person_who_takes_a_disagreement_back_is_asked_again` | 120-158 | 120-159 |

### `backend/tests/test_review_verdict_third_2026_12_19.py`

- 지키던 것: 이견 정리를 되돌린 뒤 새 검사가 합격하지 않는지.
- 지금: 같습니다. 두 번째 의견을 일반 판정으로 보냅니다.

| 시험 또는 도우미 | f48e122cc | 바꾼 뒤 |
|---|---|---|
| `test_rv3_6_after_a_disputed_reject_is_settled_and_the_settlement_undone_a_new_inspection_does_not_pass` | 309-351 | 309-352 |

### `backend/tests/test_second_check_draw_2026_12_22.py`

- 지키던 것: 기다리는 합격이 다음 검사로 옮겨 가지 않는지, 설정을 끄고 켤 때의 상태.
- 지금: 같습니다. 동의하기 전에 사진을 엽니다.

| 시험 또는 도우미 | f48e122cc | 바꾼 뒤 |
|---|---|---|
| `test_a_pass_waiting_for_its_second_person_is_not_repeated_in_a_later_inspection` | 41-68 | 42-70 |
| `_agree` | 75-78 | 77-81 |

### `backend/tests/test_shown_photo_2026_12_22.py`

- 지키던 것: 서버가 보낸 사진만 합격의 근거가 되는지.
- 지금: 같습니다. 기다린다는 표시를 읽던 단언은 현재 판정으로 바꾸었습니다.

| 시험 또는 도우미 | f48e122cc | 바꾼 뒤 |
|---|---|---|
| `test_a_first_pass_on_the_part_itself_is_recorded_and_shown_as_that` | 198-223 | 198-222 |
| `test_the_second_person_has_only_the_photo` | 244-267 | 243-266 |
| `test_a_statement_beside_a_waiting_pass_confirms_nothing` | 277-288 | 276-287 |
| `test_a_line_record_without_a_photo` | 291-316 | 290-314 |
| `test_a_manager_is_blind_only_while_holding_the_check` | 339-363 | 337-361 |

### `backend/tests/test_verdict_merge_2026_12_22.py`

- 지키던 것: 가려진 불합격을 두 번째 사람이 재검 2장으로 세는지, 그 위의 합격이 이견이 되는지.
- 지금: 두 사람이 같은 수(재검 1, 불합격 1)를 읽고, 합격은 두 번째 사람의 다른 의견으로 저장되는지 확인합니다.

| 시험 또는 도우미 | f48e122cc | 바꾼 뒤 |
|---|---|---|
| `test_a_blind_reader_counts_a_pass_waiting_for_its_second_person_once_as_waiting` | 39-47 | 삭제 |
| `test_the_current_verdict_filter_lists_a_pass_waiting_for_its_second_person_as_waiting` | 50-59 | 51-59 |
| `test_b2_the_review_screens_pass_over_someone_elses_hidden_reject_is_a_disagreement` | 62-88 | 62-92 |
| `test_a_blind_reader_counts_like_everybody` | 새로 추가 | 39-48 |

### `backend/tests/test_verdict_settlement_2026_12_20.py`

- 지키던 것: 이견은 담당자가 사유를 적어 정리할 때까지 남는지.
- 지금: 같습니다. 사진을 열지 않고 양품으로 정리하면 거절되는지를 더 확인합니다.

| 시험 또는 도우미 | f48e122cc | 바꾼 뒤 |
|---|---|---|
| `test_a_photo_disagreement_waits_until_a_manager_settles_it_with_a_reason` | 28-78 | 29-82 |

### `backend/tests/test_waiting_pass_outputs_2026_12_22.py`

- 지키던 것: 기다리는 합격이 어떤 출력에서도 합격으로 나가지 않는지.
- 지금: 같습니다. 도우미가 불합격을 바꿀 때 `override`를 보냅니다.

| 시험 또는 도우미 | f48e122cc | 바꾼 뒤 |
|---|---|---|
| `second_person` | 40-46 | 40-46 |

## 2. 서버가 사진을 보낸 기록이 있어야 합격(10절 2)과 두 번째 확인 중의 표시(10절 4)

대부분은 합격을 보내기 전에 사진을 여는 준비 단계(`photo_shown.look`)만 더했고 단언은 그대로입니다. `5d132b9d2`에서 `cb8be14c5`까지입니다.

### `backend/tests/photo_shown.py`

| 시험 또는 도우미 | 5d132b9d2 | 바꾼 뒤 |
|---|---|---|
| `store_of` | 새로 추가 | 14-18 |
| `records` | 새로 추가 | 21-26 |
| `waited` | 새로 추가 | 29-33 |
| `look` | 새로 추가 | 36-44 |
| `look_line` | 새로 추가 | 47-49 |
| `number` | 새로 추가 | 52-54 |
| `keep_line_photo` | 새로 추가 | 57-69 |

### `backend/tests/test_api_v2_audit_contract.py`

| 시험 또는 도우미 | 5d132b9d2 | 바꾼 뒤 |
|---|---|---|
| `test_review_undo_is_audited_and_stale_saves_fail` | 15-77 | 16-79 |

### `backend/tests/test_assistant_approval_delivery.py`

| 시험 또는 도우미 | 5d132b9d2 | 바꾼 뒤 |
|---|---|---|
| `test_a_card_shown_before_a_restart_cannot_be_approved_after_it` | 새로 추가 | 126-151 |

### `backend/tests/test_assistant_decision_preview.py`

| 시험 또는 도우미 | 5d132b9d2 | 바꾼 뒤 |
|---|---|---|
| `test_review_approval_records_the_screen_time_instead_of_tool_arguments` | 67-78 | 68-80 |
| `test_another_reviewer_wins_even_if_the_geometry_is_unchanged` | 110-167 | 112-170 |
| `test_claim_or_unverifiable_photo_never_writes` | 262-322 | 265-326 |

### `backend/tests/test_camera_preview_upgrade.py`

| 시험 또는 도우미 | 5d132b9d2 | 바꾼 뒤 |
|---|---|---|
| `test_existing_hold_restores_the_actual_human_result_and_never_replays_it` | 86-174 | 87-176 |

### `backend/tests/test_crosscheck_astra_fix_2026_12_20.py`

| 시험 또는 도우미 | 5d132b9d2 | 바꾼 뒤 |
|---|---|---|
| `test_line_resend_follows_project_sampling` | 32-70 | 33-73 |

### `backend/tests/test_crosscheck_followup_2026_12_19.py`

| 시험 또는 도우미 | 5d132b9d2 | 바꾼 뒤 |
|---|---|---|
| `test_a_record_whose_kept_photo_cannot_be_read_is_decided_like_one_without_a_photo` | 205-250 | 206-255 |

### `backend/tests/test_crosscheck_guard_2026_12_22.py`

| 시험 또는 도우미 | 5d132b9d2 | 바꾼 뒤 |
|---|---|---|
| `account` | 새로 추가 | 45-48 |
| `response` | 새로 추가 | 51-60 |
| `route_table` | 새로 추가 | 63-66 |
| `Copy` | 새로 추가 | 69-153 |
| `copy` | 새로 추가 | 156-166 |
| `inventory` | 새로 추가 | 169-178 |
| `reads` | 새로 추가 | 181-193 |
| `attempts` | 새로 추가 | 196-228 |
| `writes` | 새로 추가 | 231-255 |
| `test_other_writes` | 새로 추가 | 264-268 |
| `test_refusal` | 새로 추가 | 271-276 |
| `test_read_then_claim` | 새로 추가 | 279-291 |
| `test_role_change` | 새로 추가 | 294-309 |
| `test_no_body_no_pass` | 새로 추가 | 312-341 |
| `test_restart_and_same_person` | 새로 추가 | 344-356 |
| `test_settlement` | 새로 추가 | 359-390 |
| `test_delivery_clock` | 새로 추가 | 394-425 |
| `test_wall_clock_jump` | 새로 추가 | 428-443 |
| `test_no_release_on_lower_share` | 새로 추가 | 447-460 |
| `assistant` | 새로 추가 | 463-506 |
| `test_assistant` | 새로 추가 | 509-521 |
| `test_other_reads` | 새로 추가 | 532-545 |
| `test_unchanged_read` | 새로 추가 | 548-553 |
| `test_withdrawn` | 새로 추가 | 556-566 |
| `test_withdrawn_metadata` | 새로 추가 | 569-573 |
| `test_pace_during_assignment` | 새로 추가 | 576-588 |
| `test_line_statement` | 새로 추가 | 591-607 |
| `test_holding_other_blind_checks` | 새로 추가 | 610-632 |
| `test_eligible_before_claim` | 새로 추가 | 635-640 |
| `test_retroactive_draw` | 새로 추가 | 644-665 |
| `test_unrelated_row_numbers` | 새로 추가 | 668-677 |
| `test_withdrawn_memo` | 새로 추가 | 681-692 |
| `test_unrelated_report` | 새로 추가 | 696-716 |

### `backend/tests/test_crosscheck_paths.py`

| 시험 또는 도우미 | 5d132b9d2 | 바꾼 뒤 |
|---|---|---|
| `test_a_line_resend_names_the_part_after_a_persons_reject_and_after_its_undo` | 1005-1043 | 1006-1045 |
| `two_people` | 1048-1080 | 1050-1085 |
| `test_a_line_pass_the_setting_selects_waits_for_a_different_person` | 1098-1139 | 1103-1144 |
| `test_the_route_the_queue_and_the_assistant_agree_on_every_kind_of_line_record` | 1291-1471 | 1296-1477 |
| `test_an_assistant_approval_is_that_persons_decision_and_never_the_second_persons` | 1474-1538 | 1480-1553 |

### `backend/tests/test_crosscheck_review_guard_2026_12_20.py`

| 시험 또는 도우미 | 5d132b9d2 | 바꾼 뒤 |
|---|---|---|
| `test_line_pending_pass_does_not_reveal_first_opinion` | 197-209 | 197-209 |

### `backend/tests/test_crosscheck_verdict.py`

| 시험 또는 도우미 | 5d132b9d2 | 바꾼 뒤 |
|---|---|---|
| `decide` | 86-88 | 87-92 |
| `disagree` | 144-153 | 148-158 |

### `backend/tests/test_crosscheck_verdict_second_2026_12_19.py`

| 시험 또는 도우미 | 5d132b9d2 | 바꾼 뒤 |
|---|---|---|
| `test_line_reject_not_undone_by_a_different_reviewers_pass` | 131-140 | 132-141 |
| `test_two_reviewers_same_revision_and_resend_during_commit` | 340-365 | 341-366 |

### `backend/tests/test_day_one_routing.py`

| 시험 또는 도우미 | 5d132b9d2 | 바꾼 뒤 |
|---|---|---|
| `test_delete_preserves_pending_field_reviews_until_last_agreement` | 507-556 | 508-561 |

### `backend/tests/test_inspection_carry.py`

| 시험 또는 도우미 | 5d132b9d2 | 바꾼 뒤 |
|---|---|---|
| `test_worker_carry_block_and_resolution` | 147-219 | 148-222 |
| `test_held_model_carries_identical_decision_without_new_evidence` | 361-404 | 364-408 |
| `test_audit_sample_is_reviewed_again_and_recorded_separately` | 428-455 | 432-460 |
| `test_review_can_confirm_or_overturn_an_automatic_detection_reject` | 517-556 | 522-562 |
| `test_an_automatic_pass_needs_the_carried_decision_rule_and_the_pass_invariant_to_allow_it` | 559-619 | 565-627 |

### `backend/tests/test_inspection_runs.py`

| 시험 또는 도우미 | 5d132b9d2 | 바꾼 뒤 |
|---|---|---|
| `test_sorting_folder_recovery_and_copy` | 46-170 | 47-172 |
| `test_second_check_page_ignores_verdict_and_keeps_position_after_agreement` | 275-336 | 277-342 |
| `test_second_check_belongs_only_to_the_current_human_sorting_decision` | 339-399 | 345-409 |
| `test_review_order_across_pages_and_held_load` | 692-759 | 702-770 |
| `test_overlapping_review_commits_verify_every_revision_and_keep_both_ledgers_atomic` | 840-928 | 851-946 |

### `backend/tests/test_legacy_decision_projection.py`

| 시험 또는 도우미 | 5d132b9d2 | 바꾼 뒤 |
|---|---|---|
| `test_upgrade_retracts_an_accept_before_queue_export_or_training` | 18-120 | 19-122 |

### `backend/tests/test_legacy_model_inputs.py`

| 시험 또는 도우미 | 5d132b9d2 | 바꾼 뒤 |
|---|---|---|
| `test_upgrade_holds_old_model_even_after_the_bad_photo_was_excluded` | 19-131 | 20-133 |

### `backend/tests/test_ocr_family.py`

| 시험 또는 도우미 | 5d132b9d2 | 바꾼 뒤 |
|---|---|---|
| `test_installed_reader_inspects_new_serials` | 390-435 | 391-437 |

### `backend/tests/test_review_astra_walk_2026_12_19.py`

| 시험 또는 도우미 | 5d132b9d2 | 바꾼 뒤 |
|---|---|---|
| `test_a_line_pass_is_not_answered_before_a_second_person_agrees` | 19-60 | 20-63 |

### `backend/tests/test_review_claims.py`

| 시험 또는 도우미 | 5d132b9d2 | 바꾼 뒤 |
|---|---|---|
| `test_takeover_permissions_audit_and_expiry` | 89-149 | 89-152 |

### `backend/tests/test_review_claude_guard_2026_12_22.py`

| 시험 또는 도우미 | 5d132b9d2 | 바꾼 뒤 |
|---|---|---|
| `test_assistant_cannot_give_the_second_opinion_without_the_photo` | 53-76 | 55-80 |
| `test_assistant_pass_needs_the_time_the_card_was_open` | 82-97 | 86-102 |
| `test_a_script_cannot_pass_a_photo_that_was_never_opened` | 103-125 | 108-130 |
| `test_second_person_does_not_receive_the_first_region_answers` | 134-177 | 136-178 |
| `test_an_unconfirmed_pass_is_not_repeated_as_final` | 246-257 | 247-259 |
| `comparable` | 260-265 | 262-270 |
| `test_no_read_route_tells_the_second_person_which_verdict_is_hidden` | 268-293 | 313-325 |
| `test_the_second_person_is_blind_in_every_role` | 296-310 | 603-616 |
| `test_second_check_pass_disputes_the_hidden_reject` | 328-338 | 634-645 |
| `test_assistant_pass_does_not_replace_the_hidden_reject` | 361-379 | 668-687 |
| `read_everything` | 새로 추가 | 273-290 |
| `same_answers` | 새로 추가 | 293-297 |
| `_first_difference` | 새로 추가 | 300-305 |
| `collecting_evidence` | 새로 추가 | 328-344 |
| `test_no_read_route_tells_that_a_miss_was_charged` | 새로 추가 | 347-362 |
| `first_opinion` | 새로 추가 | 365-373 |
| `camera` | 새로 추가 | 376-388 |
| `test_no_read_route_tells_it_for_a_live_inspection` | 새로 추가 | 391-414 |
| `figures` | 새로 추가 | 425-428 |
| `test_a_refused_total_does_not_tell_that_a_photo_was_decided` | 새로 추가 | 431-452 |
| `test_a_refused_total_forgets_a_deleted_inspection_and_other_projects_are_not_refused` | 새로 추가 | 455-475 |
| `line_records` | 새로 추가 | 478-520 |
| `test_no_read_route_tells_that_a_line_photo_was_passed` | 새로 추가 | 523-540 |
| `test_the_decision_number_of_a_line_photo_changes_and_does_not_count` | 새로 추가 | 543-565 |
| `test_no_refusal_tells_that_a_line_photo_was_passed` | 새로 추가 | 568-600 |

### `backend/tests/test_review_confirm_binding_2026_12_19.py`

| 시험 또는 도우미 | 5d132b9d2 | 바꾼 뒤 |
|---|---|---|
| `test_a_confirmation_lands_only_on_the_addressed_photo` | 29-44 | 31-48 |
| `test_a_confirmation_for_a_revision_no_longer_shown_is_refused` | 47-73 | 51-78 |

### `backend/tests/test_review_pace_2026_12_20.py`

| 시험 또는 도우미 | 5d132b9d2 | 바꾼 뒤 |
|---|---|---|
| `test_a_hasty_pass_is_refused_a_hasty_reject_accepted_and_the_value_kept_with_the_decision` | 83-115 | 삭제 |
| `test_a_line_record_takes_the_same_rule_and_is_counted_with_the_photos` | 118-149 | 122-158 |
| `test_a_blind_second_check_hides_the_first_decision_and_takes_the_persons_own_verdict` | 176-237 | 185-247 |
| `test_an_upgraded_and_a_restored_installation_keep_what_was_measured` | 249-302 | 259-313 |
| `test_a_pass_needs_the_photo_served_a_reject_does_not_and_the_reported_time_is_kept` | 새로 추가 | 85-119 |

### `backend/tests/test_review_verdict_third_2026_12_19.py`

| 시험 또는 도우미 | 5d132b9d2 | 바꾼 뒤 |
|---|---|---|
| `confirmer` | 53-63 | 54-66 |
| `test_rv3_2_undoing_an_agreed_line_pass_does_not_bring_back_the_carried_pass_over_a_reject` | 94-117 | 97-121 |

### `backend/tests/test_shown_photo_2026_12_22.py`

| 시험 또는 도우미 | 5d132b9d2 | 바꾼 뒤 |
|---|---|---|
| `refused` | 새로 추가 | 24-26 |
| `run` | 새로 추가 | 29-35 |
| `test_a_pass_counts_from_the_moment_the_server_sent_the_photo` | 새로 추가 | 38-54 |
| `test_opening_the_photo_again_does_not_restart_the_time` | 새로 추가 | 57-64 |
| `test_the_record_belongs_to_the_account_that_received_the_photo` | 새로 추가 | 67-73 |
| `test_a_thumbnail_a_tile_or_the_photo_facts_are_not_the_photo` | 새로 추가 | 76-81 |
| `test_a_photo_sent_to_the_model_is_not_a_photo_a_person_saw` | 새로 추가 | 84-96 |
| `test_a_browser_asks_again_so_the_next_account_on_the_same_computer_is_recorded` | 새로 추가 | 99-106 |
| `test_a_damaged_or_blocked_store_refuses_the_pass_and_still_shows_the_photo` | 새로 추가 | 109-120 |
| `test_a_record_ahead_of_the_clock_is_replaced` | 새로 추가 | 123-129 |
| `test_a_first_pass_on_the_part_itself_is_recorded_and_shown_as_that` | 새로 추가 | 132-157 |
| `test_a_project_can_switch_that_basis_off` | 새로 추가 | 160-175 |
| `test_the_second_person_has_only_the_photo` | 새로 추가 | 178-196 |
| `test_a_line_record_without_a_photo` | 새로 추가 | 199-221 |
| `test_a_line_photo_is_recorded_when_its_review_picture_is_sent` | 새로 추가 | 224-241 |
| `test_a_manager_is_blind_only_while_holding_the_check` | 새로 추가 | 244-268 |

### `backend/tests/test_verdict_enumeration.py`

| 시험 또는 도우미 | 5d132b9d2 | 바꾼 뒤 |
|---|---|---|
| `_real_photo_act` | 469-507 | 470-509 |
| `test_real_stack_every_sequence_on_a_photo_that_repeats_a_persons_pass` | 576-602 | 578-605 |
| `test_real_stack_every_sequence_on_a_line_record` | 664-704 | 667-714 |

## 3. 시계와 전송 기준, 그 뒤 거두어들인 한 사람만의 보기

`f027c1c08`에서 `f9c2fead3`까지입니다. 한 사람만의 보기를 확인하던 시험은 1절에서 다시 바뀌었습니다.

### `backend/tests/photo_shown.py`

| 시험 또는 도우미 | f027c1c08 | 바꾼 뒤 |
|---|---|---|
| `records` | 21-26 | 21-26 |
| `waited` | 29-33 | 29-33 |

### `backend/tests/test_api_v2_reports.py`

| 시험 또는 도우미 | f027c1c08 | 바꾼 뒤 |
|---|---|---|
| `test_inspection_report_links_second_checks_only_to_their_decision_revision` | 216-284 | 216-285 |

### `backend/tests/test_assistant_settings_preview.py`

| 시험 또는 도우미 | f027c1c08 | 바꾼 뒤 |
|---|---|---|
| `check_settings_approval` | 49-152 | 49-152 |

### `backend/tests/test_crosscheck_astra_fix_2026_12_20.py`

| 시험 또는 도우미 | f027c1c08 | 바꾼 뒤 |
|---|---|---|
| `test_line_resend_follows_project_sampling` | 33-73 | 33-73 |

### `backend/tests/test_crosscheck_guard_2026_12_22.py`

| 시험 또는 도우미 | f027c1c08 | 바꾼 뒤 |
|---|---|---|
| `response` | 51-60 | 72-83 |
| `Copy` | 69-153 | 92-183 |
| `writes` | 231-255 | 261-287 |
| `test_refusal` | 271-276 | 303-317 |
| `test_read_then_claim` | 279-291 | 320-333 |
| `test_role_change` | 294-309 | 336-352 |
| `test_no_body_no_pass` | 312-341 | 355-384 |
| `test_restart_and_same_person` | 344-356 | 387-399 |
| `test_settlement` | 359-390 | 402-432 |
| `test_delivery_clock` | 394-425 | 436-466 |
| `test_wall_clock_jump` | 428-443 | 469-483 |
| `test_no_release_on_lower_share` | 447-460 | 487-501 |
| `assistant` | 463-506 | 504-547 |
| `test_assistant` | 509-521 | 550-561 |
| `test_other_reads` | 532-545 | 572-587 |
| `test_unchanged_read` | 548-553 | 590-594 |
| `test_withdrawn` | 556-566 | 597-606 |
| `test_withdrawn_metadata` | 569-573 | 609-612 |
| `test_pace_during_assignment` | 576-588 | 615-626 |
| `test_line_statement` | 591-607 | 629-645 |
| `test_holding_other_blind_checks` | 610-632 | 648-673 |
| `test_eligible_before_claim` | 635-640 | 676-687 |
| `test_retroactive_draw` | 644-665 | 690-704 |
| `test_withdrawn_memo` | 681-692 | 720-730 |
| `test_unrelated_report` | 696-716 | 734-753 |
| `waiting_photo` | 새로 추가 | 52-56 |
| `answer` | 새로 추가 | 59-61 |
| `opinion` | 새로 추가 | 64-69 |

### `backend/tests/test_crosscheck_paths.py`

| 시험 또는 도우미 | f027c1c08 | 바꾼 뒤 |
|---|---|---|
| `test_a_line_pass_the_setting_selects_waits_for_a_different_person` | 1103-1144 | 1103-1144 |
| `test_a_line_reject_takes_effect_at_once_and_a_disagreement_waits_for_a_person` | 1147-1184 | 1147-1184 |
| `test_an_assistant_approval_is_that_persons_decision_and_never_the_second_persons` | 1480-1553 | 1480-1553 |

### `backend/tests/test_crosscheck_review_guard_2026_12_20.py`

| 시험 또는 도우미 | f027c1c08 | 바꾼 뒤 |
|---|---|---|
| `blind` | 38-52 | 38-53 |
| `test_second_reviewer_cannot_read_first_verdict` | 60-89 | 61-93 |
| `test_second_pass_must_dispute_the_first_reject` | 92-102 | 96-104 |
| `test_blind_search_and_aggregate_cannot_reconstruct_the_first_verdict` | 105-120 | 107-122 |
| `test_setting_change_during_claim_and_cached_agreement` | 148-162 | 150-167 |
| `test_line_pending_pass_does_not_reveal_first_opinion` | 197-209 | 202-214 |
| `test_csv_from_remote_browser_keeps_site_zone` | 285-292 | 290-298 |

### `backend/tests/test_first_opinion_unseen_2026_12_22.py`

| 시험 또는 도우미 | f027c1c08 | 바꾼 뒤 |
|---|---|---|
| `test_a_first_opinion_on_an_inspected_photo_tells_only_that_it_waits` | 112-135 | 삭제 |
| `test_a_first_opinion_on_an_inspected_photo_changes_nothing` | 새로 추가 | 112-134 |
| `test_a_pass_an_undo_brings_back_is_still_asked_of_a_hidden_reader` | 새로 추가 | 142-161 |

### `backend/tests/test_inspection_runs.py`

| 시험 또는 도우미 | f027c1c08 | 바꾼 뒤 |
|---|---|---|
| `test_second_check_belongs_only_to_the_current_human_sorting_decision` | 345-409 | 345-410 |
| `test_overlapping_review_commits_verify_every_revision_and_keep_both_ledgers_atomic` | 851-946 | 852-942 |

### `backend/tests/test_open_totals_2026_12_23.py`

| 시험 또는 도우미 | f027c1c08 | 바꾼 뒤 |
|---|---|---|
| `three` | 새로 추가 | 29-51 |
| `report` | 새로 추가 | 54-66 |
| `test_an_inspection_report_counts_a_waiting_photo_as_undecided` | 새로 추가 | 69-80 |
| `test_a_report_shows_only_the_answers_on_areas_that_the_reader_may_know` | 새로 추가 | 83-98 |
| `test_a_copy_puts_a_waiting_photo_with_the_ones_to_check` | 새로 추가 | 101-115 |
| `candidates` | 새로 추가 | 118-122 |
| `test_the_field_summary_opens_and_counts_a_waiting_photo_as_undecided` | 새로 추가 | 125-143 |
| `test_a_photo_that_waits_unseen_is_refused_by_name_for_the_comparison_set` | 새로 추가 | 146-155 |
| `test_calibration_uses_the_older_confirmation_a_waiting_one_would_replace` | 새로 추가 | 158-180 |
| `left` | 새로 추가 | 186-194 |
| `test_the_two_lines_of_what_is_left_add_up_to_the_photos` | 새로 추가 | 197-213 |
| `test_an_inspector_finds_the_waiting_photos_among_the_re_checks_only` | 새로 추가 | 216-222 |
| `test_a_record_without_a_model_number_does_not_close_the_list` | 새로 추가 | 228-249 |

### `backend/tests/test_reader_view_2026_12_23.py`

| 시험 또는 도우미 | f027c1c08 | 바꾼 뒤 |
|---|---|---|
| `entry` | 새로 추가 | 17-18 |
| `weigh` | 새로 추가 | 21-24 |
| `test_what_a_hidden_reader_sees_of_a_history` | 새로 추가 | 27-47 |
| `given` | 새로 추가 | 55-60 |
| `test_a_second_opinion_given_without_the_first_is_recorded_as_such` | 새로 추가 | 63-69 |
| `own` | 새로 추가 | 72-74 |
| `test_a_second_opinion_that_could_know_the_first_is_not_recorded_as_given_without_it` | 새로 추가 | 77-92 |
| `test_an_answer_before_the_first_opinion_does_not_count_against_it` | 새로 추가 | 95-96 |
| `test_a_shortened_record_of_access_changes_proves_nothing` | 새로 추가 | 99-103 |
| `test_a_percentage_raised_later_counts_only_where_it_draws_the_decision` | 새로 추가 | 106-115 |
| `first_opinion` | 새로 추가 | 118-130 |
| `test_a_pass_copy_taken_back_is_listed_only_for_who_may_know_the_decision` | 새로 추가 | 133-148 |
| `test_the_disk_use_an_inspector_reads_does_not_grow_with_a_decision` | 새로 추가 | 151-163 |
| `test_the_view_is_not_used_where_nothing_is_hidden` | 새로 추가 | 166-177 |
| `test_the_ordinary_answer_of_a_hidden_reader_is_the_second_opinion_and_says_so` | 새로 추가 | 180-194 |
| `test_a_page_of_decisions_reads_the_project_state_as_often_as_one_row_does` | 새로 추가 | 197-208 |

### `backend/tests/test_review_astra_walk_2026_12_19.py`

| 시험 또는 도우미 | f027c1c08 | 바꾼 뒤 |
|---|---|---|
| `test_a_line_pass_is_not_answered_before_a_second_person_agrees` | 20-63 | 20-63 |

### `backend/tests/test_review_claude_guard_2026_12_22.py`

| 시험 또는 도우미 | f027c1c08 | 바꾼 뒤 |
|---|---|---|
| `test_assistant_cannot_give_the_second_opinion_without_the_photo` | 57-82 | 68-99 |
| `test_a_script_cannot_pass_a_photo_that_was_never_opened` | 110-132 | 127-148 |
| `test_second_person_does_not_receive_the_first_region_answers` | 138-180 | 154-191 |
| `test_second_person_cannot_replace_a_region_answer_that_is_hidden` | 183-200 | 삭제 |
| `test_a_repeat_does_not_show_the_hidden_first_verdict` | 203-228 | 216-240 |
| `test_a_returned_photo_does_not_name_the_hidden_first_verdict` | 231-246 | 243-257 |
| `figures` | 427-430 | 438-442 |
| `test_a_refused_total_does_not_tell_that_a_photo_was_decided` | 433-454 | 삭제 |
| `test_a_refused_total_forgets_a_deleted_inspection_and_other_projects_are_not_refused` | 457-479 | 삭제 |
| `test_an_open_total_counts_a_waiting_line_pass_as_undecided` | 554-584 | 삭제 |
| `test_the_decision_number_of_a_line_photo_changes_and_does_not_count` | 587-609 | 삭제 |
| `test_no_refusal_tells_that_a_line_photo_was_passed` | 612-644 | 616-648 |
| `first_rejects` | 668-675 | 672-679 |
| `test_second_check_pass_disputes_the_hidden_reject` | 678-689 | 682-690 |
| `test_assistant_pass_does_not_replace_the_hidden_reject` | 712-731 | 713-732 |
| `waiting` | 새로 추가 | 48-56 |
| `test_an_answer_on_an_area_beside_a_hidden_one_replaces_nothing` | 새로 추가 | 194-213 |
| `test_a_total_does_not_tell_that_a_photo_was_decided_and_is_never_refused` | 새로 추가 | 445-463 |
| `test_no_total_is_refused_while_a_photo_waits_for_its_second_person` | 새로 추가 | 466-492 |
| `test_a_total_counts_a_waiting_line_pass_as_undecided` | 새로 추가 | 567-587 |
| `test_the_decision_number_of_a_line_photo_does_not_move_with_a_hidden_pass` | 새로 추가 | 590-613 |

### `backend/tests/test_review_pace_2026_12_20.py`

| 시험 또는 도우미 | f027c1c08 | 바꾼 뒤 |
|---|---|---|
| `test_blind_reader_and_manager_get_different_views` | 316-337 | 316-338 |

### `backend/tests/test_review_security_third_rc_guard_1_2026_12_22.py`

| 시험 또는 도우미 | f027c1c08 | 바꾼 뒤 |
|---|---|---|
| `test_taking_back_a_hidden_decision_does_not_tell_what_it_was` | 새로 추가 | 19-36 |
| `test_the_part_statement_is_answered_alike_whether_or_not_a_pass_waits` | 새로 추가 | 39-52 |

### `backend/tests/test_review_verdict_fourth_2026_12_19.py`

| 시험 또는 도우미 | f027c1c08 | 바꾼 뒤 |
|---|---|---|
| `test_rv4_7_a_pass_an_undo_brings_back_keeps_its_second_person_check` | 230-257 | 230-259 |

### `backend/tests/test_review_verdict_third_2026_12_19.py`

| 시험 또는 도우미 | f027c1c08 | 바꾼 뒤 |
|---|---|---|
| `test_rv3_6_after_a_disputed_reject_is_settled_and_the_settlement_undone_a_new_inspection_does_not_pass` | 292-330 | 292-331 |

### `backend/tests/test_shown_photo_2026_12_22.py`

| 시험 또는 도우미 | f027c1c08 | 바꾼 뒤 |
|---|---|---|
| `test_a_browser_asks_again_so_the_next_account_on_the_same_computer_is_recorded` | 99-106 | 삭제 |
| `test_the_second_person_has_only_the_photo` | 178-196 | 244-267 |
| `test_a_line_record_without_a_photo` | 199-221 | 290-315 |
| `test_a_manager_is_blind_only_while_holding_the_check` | 244-268 | 338-362 |
| `test_a_copy_the_browser_already_has_is_never_the_photo` | 새로 추가 | 99-113 |
| `test_a_transfer_that_ended_early_is_not_the_photo` | 새로 추가 | 116-148 |
| `test_a_photo_opened_before_the_server_restarted_is_opened_again` | 새로 추가 | 151-159 |
| `test_the_time_does_not_follow_the_calendar_clock` | 새로 추가 | 162-172 |
| `checks` | 새로 추가 | 270-274 |
| `test_a_statement_beside_a_waiting_pass_confirms_nothing` | 새로 추가 | 277-287 |

### `backend/tests/test_verdict_enumeration.py`

| 시험 또는 도우미 | f027c1c08 | 바꾼 뒤 |
|---|---|---|
| `_real_photo_act` | 470-509 | 470-503 |
| `test_real_stack_every_sequence_on_an_inspected_photo_the_model_passed` | 555-575 | 549-569 |
| `test_real_stack_every_sequence_on_a_photo_that_repeats_a_persons_pass` | 578-605 | 572-599 |

## 4. 설정과 안내서의 문장

설정 이름은 `앞선 판정을 표시하지 않고 확인`에서 `첫 확인자의 이름과 의견을 표시하지 않고 확인`으로 바꾸었습니다. 안내서의 문장은 아래와 같이 바꾸었습니다.

### 뺀 문장

- 설정 아래의 `앞선 판정을 표시하지 않고 확인`은 처음부터 켜져 있습니다.
- 켜 두면 검사자에게는 다른 사람이 먼저 판정해 두 번째 의견을 기다리는 사진이 아직 아무도 판정하지 않은 사진과 똑같이 나옵니다.
- 목록의 순서와 장수, 기록 번호, 내려받은 파일, 결정 기록, 도우미의 답에도 앞선 판정을 표시하지 않습니다.
- 검사자는 재검 목록에서 그 사진을 평소처럼 판정하고, 서버가 앞선 판정과 비교해 동의 또는 다른 의견으로 기록합니다.
- 표시된 영역마다 다른 사람이 고른 답도 사진의 판정이 끝날 때까지 검사자에게 표시하지 않습니다.
- 의견과 함께 제출 조건을 저장합니다.
- 첫 판정이 저장될 때부터 의견을 낼 때까지 계속 앞선 판정을 볼 수 없는 역할이었고 첫 판정 때 두 사람 확인이 켜져 있었으면 `첫 판정이 가려진 상태에서 제출`, 아니면 `첫 판정을 볼 수 있는 상태에서 제출`입니다.
- 이 조건을 저장하기 전의 의견은 `기록 없음`입니다.
- 두 번째 의견을 기다리는 사진이 있어도 닫히는 화면은 없습니다.
- 검사자의 운영 추이, 변화 감지, 판정 요약, 첫날 기준 맞춤, 현장에서 배운 것, 보고서와 결과 복사는 기다리는 사진을 아직 판정하지 않은 사진으로 셉니다.
- 그래서 같은 때 담당자가 만든 보고서와 장수가 다를 수 있습니다.
- 담당자가 만든 보고서 파일에는 기다리는 판정도 들어 있으므로, 두 사람 확인을 마치기 전에는 검사자에게 전달하지 마십시오.
- 자동 합격 근거의 확인 수와 놓친 수도 검사자에게 표시하지 않습니다.
- 담당자나 관리자도 두 번째 확인을 맡고 있는 동안에는 대기 중인 첫 판정을 볼 수 없고, 집계와 보고서도 그 사진을 판정하지 않은 사진으로 셉니다.
- 확인을 마치거나 맡기를 해제하면 다시 볼 수 있습니다.
- 맡기 전에 다른 곳에서 앞선 판정을 보았는지는 제품이 확인하지 않습니다.
- 같은 사진의 다른 검사와 그 사진이 들어간 복사 폴더에서는 기다리는 판정이 있다는 사실을 짐작할 수 있습니다.
- 제출 조건은 화면과 파일에 표시하지 않았다는 기록이며, 두 번째 사람이 앞선 판정을 몰랐다는 보증이 아닙니다.
- 도우미에서 두 사람 확인 설정을 바꿀 때는 승인 카드에서 켜짐·꺼짐과 앞선 판정 표시의 변경 전후를 함께 확인하십시오.
- 어떤 판정이었는지는 보이지 않으므로 두 번째 사람이 그 사진을 열어도 첫 판정을 알 수 없습니다.
- 그 뒤의 `두 번째 의견 제출 조건` 열에는 `첫 판정이 가려진 상태에서 제출`, `첫 판정을 볼 수 있는 상태에서 제출`, `기록 없음` 가운데 하나가 들어갑니다.
- 앞선 판정을 표시하지 않는 설정에서는 검사자의 목록과 파일에 대기 중인 판정이 나오지 않습니다.
- 다른 사람에게는 앞선 판정이 표시되지 않으므로 사진만 보고 판정합니다.
- 처음 설정(`앞선 판정을 표시하지 않고 확인`)에서는 검사자에게 두 사람 확인을 따로 알리지 않습니다.
- 다른 사람이 먼저 판정해 두 번째 의견을 기다리는 사진도 아직 아무도 판정하지 않은 사진과 똑같이 `재검 확인`에 나오므로, 모든 사진을 사진만 보고 판정하십시오.
- 두 번째 의견이었다면 서버가 앞선 판정과 비교해 같으면 동의로, 다르면 다른 의견으로 기록합니다.
- 같은 사진의 다른 검사나 복사 폴더에서는 앞선 판정이 있다는 사실을 짐작할 수 있으므로, 이 설정이 첫 판정을 모르는 확인을 보장하지는 않습니다.
- 설정이 켜져 있는 동안 담당자·관리자에게는 맡은 사진의 판정 표시 자리에 `앞선 판정 표시 안 함`이 나옵니다.
- 앞선 판정을 표시하지 않는 확인에서는 `이 사진을 직접 판정하십시오.`가 나옵니다.
- 고른 판정이 앞선 판정과 같으면 동의로, 다르면 다른 의견으로 기록됩니다.
- 앞선 판정이 보이는 확인에서는 `○○님이 먼저 확정한 판정: 불합격` 아래에 `이 판정에 동의하십니까?`가 나옵니다.
- 앞선 판정이 보이는 확인에서는 첫 판정 단축키(`F`, `P`)를 쓰지 않습니다.
- 앞선 판정을 보이는 설정의 화면이며, `불합격`은 첫 사람이 확정한 판정입니다.
- 처음 설정에서 두 번째 확인을 맡은 담당자·관리자에게는 이 자리에 `앞선 판정 표시 안 함`이 나오고, `합격` 또는 `불합격`을 직접 고릅니다.
- 두 사람 확인(앞선 판정 표시 안 함, 처음 설정, 담당자·관리자) | `P`, `F` | 직접 합격, 불합격으로 판정합니다.
- 앞선 판정과 같으면 동의, 다르면 다른 의견으로 기록됩니다.
- 두 사람 확인(앞선 판정 표시) | `A`, `D` | 첫 판정에 동의, 다른 의견.
- `두 사람 확인`은 켜짐·꺼짐과 함께 앞선 판정을 표시할지도 확인합니다.
- `두 사람 확인`을 저장하기 전에 다른 사람이 첫 판정 표시를 바꾼 경우에도 저장을 중단합니다.

### 넣은 문장

- 설정 아래의 `첫 확인자의 이름과 의견을 표시하지 않고 확인`은 처음부터 켜져 있습니다.
- 켜 두면 두 번째 의견을 낼 수 있는 사람에게 본인 판정을 저장할 때까지 첫 확인자의 이름과 의견을 표시하지 않습니다.
- 판정 시각, 메모, 이력도 함께 표시하지 않습니다.
- 검사자에게는 이 사진이 일반 재검으로 나오고, 두 번째 의견이 필요하다는 안내나 기다리는 장수는 나오지 않습니다.
- 검사자는 재검 목록에서 그 사진을 평소처럼 판정하고, 서버가 첫 의견과 비교해 동의 또는 다른 의견으로 기록합니다.
- 담당자와 관리자에게는 두 번째 확인을 맡고 있는 동안에만 첫 확인자의 이름과 의견을 표시하지 않고, 확인을 마치거나 맡기를 해제하면 다시 표시합니다.
- 보기 전용과 라벨러에게는 모두 표시합니다.
- 사진의 현재 판정과 장수는 이 설정과 관계없이 모든 사람에게 같습니다.
- 기다리는 합격은 누구에게나 `재검`이고, 사람이 불합격으로 판정한 사진은 누구에게나 바로 `불합격`입니다.
- 보고서, 집계, 복사 폴더도 같은 판정과 장수를 씁니다.
- 담당자가 만든 보고서 파일에는 첫 확인자의 이름과 의견이 들어 있으므로, 두 사람 확인을 마치기 전에는 검사자에게 전달하지 마십시오.
- 두 번째 의견에는 저장할 때까지 그 계정에 첫 확인자의 이름과 의견을 표시했는지를 함께 저장합니다.
- 첫 판정이 저장될 때부터 의견을 낼 때까지 계속 표시하지 않았으면 `표시하지 않음`, 표시했거나 확인할 수 없으면 `표시했거나 확인할 수 없음`입니다.
- 이 사실을 저장하기 전의 의견은 `기록 없음`입니다.
- 두 번째 사람이 첫 의견을 그 전에 보았거나 다른 곳에서 알게 되었는지는 제품이 확인하지 않습니다.
- 도우미에서 두 사람 확인 설정을 바꿀 때는 승인 카드에서 켜짐·꺼짐과 첫 확인자의 이름과 의견 표시의 변경 전후를 함께 확인하십시오.
- 어떤 판정이었는지는 새 검사에 표시하지 않습니다.
- 그 뒤의 `첫 확인자의 이름과 의견 표시 여부` 열에는 두 번째 의견을 저장할 때까지 그 계정에 표시했는지가 `표시하지 않음`, `표시했거나 확인할 수 없음`, `기록 없음` 가운데 하나로 들어갑니다.
- 첫 확인자의 이름과 의견을 표시하지 않는 설정에서는 검사자의 목록과 파일에도 현재 판정이 같게 나오고, 첫 확인자의 이름과 의견, 시각, 메모, 대기 표시는 나오지 않습니다.
- 다른 사람에게는 첫 확인자의 이름과 의견을 표시하지 않으므로 사진을 보고 직접 판정합니다.
- 처음 설정(`첫 확인자의 이름과 의견을 표시하지 않고 확인`)에서는 검사자에게 두 사람 확인을 따로 알리지 않습니다.
- 다른 사람이 먼저 합격으로 판정해 두 번째 의견을 기다리는 사진은 일반 재검으로 `재검 확인`에 나옵니다.
- 본인 판정을 저장할 때까지 첫 확인자의 이름과 의견, 판정 시각, 메모, 이력은 표시하지 않습니다.
- 사진을 보고 평소처럼 판정하십시오.
- 두 번째 의견이었다면 서버가 첫 의견과 비교해 같으면 동의로, 다르면 다른 의견으로 기록합니다.
- 사진의 현재 판정과 장수는 모든 사람에게 같게 나옵니다.
- 다른 사람이 불합격으로 판정한 사진은 바로 `불합격`이며 재검 목록에 나오지 않습니다.
- 첫 확인자의 이름과 의견을 표시하지 않는 확인에서는 `이 사진을 직접 판정하십시오.`가 나옵니다.
- 고른 판정이 첫 의견과 같으면 동의로, 다르면 다른 의견으로 기록됩니다.
- 첫 확인자의 이름과 의견을 표시하는 확인에서는 `○○님이 먼저 확정한 판정: 불합격` 아래에 `이 판정에 동의하십니까?`가 나옵니다.
- 첫 확인자의 이름과 의견을 표시하는 확인에서는 첫 판정 단축키(`F`, `P`)를 쓰지 않습니다.
- 첫 확인자의 이름과 의견을 표시하는 설정의 화면이며, `불합격`은 첫 사람이 확정한 판정입니다.
- 처음 설정에서 두 번째 확인을 맡은 담당자·관리자에게는 이 자리에 사진의 현재 판정이 나오고, `합격` 또는 `불합격`을 직접 고릅니다.
- 두 사람 확인(첫 확인자의 이름과 의견 표시 안 함, 처음 설정, 담당자·관리자) | `P`, `F` | 직접 합격, 불합격으로 판정합니다.
- 첫 의견과 같으면 동의, 다르면 다른 의견으로 기록됩니다.
- 두 사람 확인(첫 확인자의 이름과 의견 표시) | `A`, `D` | 첫 판정에 동의, 다른 의견.
- `두 사람 확인`은 켜짐·꺼짐과 함께 첫 확인자의 이름과 의견을 표시할지도 확인합니다.
- `두 사람 확인`을 저장하기 전에 다른 사람이 첫 확인자의 이름과 의견 표시를 바꾼 경우에도 저장을 중단합니다.

## 5. `3b8020416`을 합치면서 바꾼 시험

앞 절의 줄 번호는 합치기 전의 것입니다. 아래는 합치면서 이름이나 기대가 바뀐 시험입니다. 근거는 `verdictout-report-2026-12-23.md`의 절 번호 또는 “첫 불합격은 누구에게나 바로 불합격”(결정 A), “첫 의견을 표시하지 않는 사람에게는 보고서를 만들지 않음”(결정 B)입니다.

| 파일 | 시험 | 바뀐 점 | 근거 |
|---|---|---|---|
| `test_first_opinion_unseen_2026_12_22.py` | `test_taking_back_a_pass_of_somebody_else_that_waits_is_refused_and_leaves_no_trace` | `…a_verdict_of…`에서 이름을 바꿈. 합격만 `no_decision` | A |
| 같음 | `test_taking_back_a_reject_of_somebody_else_is_the_second_opinion_and_the_photo_a_recheck` | 새로 추가 | A |
| `test_review_security_third_rc_guard_1_2026_12_22.py` | `test_taking_back_a_hidden_decision_does_not_tell_what_it_was` | 뺌. 위의 두 시험이 대신함 | A |
| `test_open_totals_2026_12_23.py` | `test_a_report_is_whole_or_refused` | `test_an_inspection_report_counts_the_same_for_every_reader`를 대신함 | B |
| 같음 | `test_the_answers_on_areas_reach_a_report_whole_or_not_at_all` | `test_a_report_shows_only_the_answers_on_areas_that_were_the_readers_own`을 대신함 | B |
| 같음 | `test_an_inspector_finds_a_waiting_pass_among_the_re_checks_only` | `…the_waiting_photos…`에서 이름을 바꿈. 첫 불합격은 두 번째 확인 1건으로 나옴 | A |
| 같음 | `left`(도우미) | 홈 화면에 기다리는 수가 따로 없음을 확인 | 17절 |
| `test_review_claude_guard_2026_12_22.py` | `test_a_total_is_the_same_whether_or_not_first_opinions_are_displayed` | 집계는 그대로 비교하고 보고서 5개 경로는 거절을 확인 | B |
| 같음 | `test_the_second_person_is_blind_in_every_role`, `first_rejects`(도우미), `test_assistant_pass_does_not_replace_the_hidden_reject` | 결정 칸이 비어 있다는 단언이 “불합격이며 이름과 시각이 없음”으로 | A |
| 같음 | `test_a_total_counts_a_waiting_line_pass_as_undecided` | 매개변수 `lowered-to-0`을 뺌. 확인을 꺼도 기다리던 합격은 풀리지 않음 | 두 사람 확인은 꺼짐 또는 모든 합격(C3) |
| `test_crosscheck_guard_2026_12_22.py` | `waiting_photo`(도우미), `test_read_then_claim`, `test_pace_during_assignment`, `test_holding_other_blind_checks` | 결정 칸이 비어 있다는 단언이 “불합격이며 이름이 없음”으로 | A |
| 같음 | `test_other_writes`, `test_no_total_is_refused_because_something_waits` | 기다리는 동안 보고서만 거절되는지 확인 | B |
| `test_crosscheck_review_guard_2026_12_20.py` | `blind`(준비), `test_setting_change_during_claim_and_cached_agreement` | 첫 불합격은 이름 없는 두 번째 확인 항목으로 나옴 | A |
| `test_crosscheck_verdict_round6_2026_12_22.py` | `_under_both_first_votes`(도우미), `vote`(도우미) | 첫 불합격은 이름 없는 두 번째 확인 항목으로 나옴. 결정이 저장된 사진에는 화면처럼 `override`를 보내지 않음 | A |
| `test_first_opinion_reader_2026_12_23.py` | `test_a_record_that_cannot_be_read_counts_as_one_that_waits_and_stops_no_page`, `test_a_stored_answer_that_cannot_be_read_keeps_no_other_photos_statement_back` | 새로 추가 | 읽을 수 없는 기록 하나가 화면을 닫지 않음 |
| `test_review_claude_guard_2026_12_22.py` | `test_second_check_pass_disputes_the_hidden_reject` | 화면이 보내는 두 번째 확인 항목과, 이전 화면이 보낼 수 있는 바로 바꾸기를 둘 다 확인 | A |
| `web/e2e-team/open-totals.spec.ts` | 전체 | 검사자와 확인을 맡은 담당자의 보고서 요청은 거절, 보기 전용은 그대로 만들어 엶 | B |
| 같음 | 할 일의 재검 수 | 역할마다 다르던 기대가 모든 역할에 같은 수로 바뀜. 기다리는 합격도 재검이며, 나눈 수는 담당자와 보기 전용에게만 보이는지 확인 | 모든 사람에게 같은 판정과 같은 수 |
| `web/e2e-team/crosscheck-guard.spec.ts` | `첫 판정을 볼 수 있던 관리자의 의견은…` | 맡은 뒤의 응답은 불합격이며 이름과 시각이 없음. 첫 확인자의 아이디가 응답에 없는지도 확인 | A |
| `web/e2e-team/waiting-pass.spec.ts` | 전체 | 합격을 보내기 전에 그 계정이 사진을 엶. 열지 않은 합격이 거절되는지도 확인. 나머지 단언은 그대로 | 10절 2 |
| `first_said.py` | `only_what_was_said`(도우미) | 보고서 내려받기는 통째로 거절되는지 확인하고, 자기가 맡은 사진 표시는 비교에서 뺌 | B |
| `test_review_claude_guard_2026_12_22.py` | `test_second_person_does_not_receive_the_first_region_answers` | 첫 불합격의 결정 칸은 불합격. 도우미는 영역 답의 승인 카드를 만들지 않고 두 사람 확인 화면을 안내 | A, 12절 |
| `test_review_guard_carry_2026_12_22.py` | `not_told`(도우미) | 첫 불합격은 이름 없는 두 번째 확인 항목으로 나옴 | A |
| `test_shown_photo_2026_12_22.py` | `test_a_manager_is_blind_only_while_holding_the_check` | 맡은 동안에도 불합격은 보이고 이름만 없음. 이름을 단언에 더함 | A |
| `test_verdict_settlement_2026_12_20.py` | `settle`(도우미) | 양품으로 정하는 사람은 사진을 먼저 엶. 열지 않은 경우의 거절은 그대로 확인 | 10절 2 |
| `test_one_verdict_at_every_exit.py` | `test_a_photo_taken_from_today_is_taken_once_and_decided_as_the_second_opinion` | 합격을 보내기 전에 사진을 엶 | 10절 2 |
| 같음 | `test_what_was_said_in_the_second_check_leaves_the_list_of_differences_like_all_others`, `test_a_difference_of_a_deleted_inspection_leaves_the_list` | 검사자는 기다리는 합격을 두 번째 확인 항목이 아니라 일반 재검에서 맡아 답함. 단언은 그대로 | 17절, 검사자에게 기다린다는 표시를 하지 않음 |
| `test_crosscheck_verdict_round6_2026_12_22.py` | `test_blind_assignee_with_management_access` | 확인을 맡은 관리자에게도 불합격은 보이고, 이름과 시각과 이력의 내용은 없음 | A |
| `test_crosscheck_join_2026_12_23.py` | `test_line_waiting_pass_after_undo` | 두 번째 사람이 라인 사진을 연 뒤 합격을 보냄. `settle`을 쓰는 시험은 도우미가 사진을 엶 | 10절 2 |
| `test_record_recovery_2026_12_23.py` | `test_j11_a_reject_nobody_can_link_holds_every_pass_until_its_author_decides_again` | 원본이 없어 열 수 없는 사진의 합격은 부품을 직접 확인했다는 내용과 함께 보냄. 내용이 없으면 거절되는지도 확인 | 10절 2 |
| `test_field_evidence.py` | `test_reviewer_revision_race` | 요청을 흉내 낸 계정에 실제 계정의 칸을 채움. 단언은 그대로 | 준비 |

## 6. 검사 사진에서 부품 직접 확인을 받지 않게 하면서 바꾼 시험

| 파일 | 시험 | 바뀐 점 |
|---|---|---|
| `test_shown_photo_2026_12_22.py` | `test_the_statement_never_stands_in_place_of_an_inspected_photo`, `test_the_second_check_takes_no_statement`, `test_a_settlement_takes_no_statement` | 새로 추가 |
| 같음 | `test_no_statement_takes_the_place_of_the_waiting_pass` | 새로 추가. 두 번째 사람의 표시는 거절되고 기다리는 합격은 첫 사람의 것으로 남으며, 첫 사람의 두 번째 합격은 409 |
| 같음 | `test_a_statement_stored_before_is_still_shown_as_that` | `test_a_first_pass_on_the_part_itself_is_recorded_and_shown_as_that`를 대신함. 표시는 저장된 기록으로 준비 |
| 같음 | `test_a_statement_beside_a_waiting_pass_is_refused_as_on_a_photo_nobody_decided` | `…_confirms_nothing`을 대신함. 저장하던 요청을 거절 |
| 같음 | `test_a_project_can_switch_that_basis_off`, `test_the_second_person_has_only_the_photo` | 첫 합격은 사진을 열고 보냄. 표시는 저장된 기록으로 준비 |
| `test_crosscheck_guard_2026_12_22.py` | `test_withdrawn_memo` | 예상된 실패 표시를 뺌. 검사 사진의 판정은 메모를 받지 않음 |
| 같음 | `test_no_release_on_lower_share` | 준비하는 합격에서 표시를 뺌. 단언은 그대로 |
| `test_record_recovery_2026_12_23.py` | `test_j11_a_reject_nobody_can_link_holds_every_pass_until_its_author_decides_again` | 원본이 없는 동안은 표시가 있어도 거절. 원본이 돌아온 뒤 사진을 열고 다시 판정 |
| `test_assistant_decision_preview.py` | `test_no_card_says_that_the_part_of_an_inspected_photo_was_checked` | 새로 추가 |
