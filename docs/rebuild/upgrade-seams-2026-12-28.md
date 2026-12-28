# 업그레이드 판정 대조와 이전 버전 복구 확인

이전 버전들이 남긴 기록 105,508건 중 검사 사진의 합격은 41,717건입니다. 개발 서버에서 같은 기록으로 복구 전후의 판단을 대조했습니다. 기존 방식은 합격 폴더에 26,265장을 남기고 15,452장을 뺐습니다. 사진마다 판정 이력을 다시 읽으면 **24,042장이 남고 17,675장이 나갑니다.** 추가로 빠진 2,223장은 검사 화면에서도 재검입니다. 이미 빠지던 66장은 한 사람만 확인한 경우에서 판정 이력으로 합격을 확인할 수 없는 경우로 이유가 바뀌었습니다.

| 복구할 때의 판단 | 기존 방식 | 수정 후 |
| --- | ---: | ---: |
| 합격 유지 | 26,265 | 24,042 |
| 두 번째 사람의 확인을 기다림 | 10,911 | 10,845 |
| 두 사람의 판정이 다름 | 366 | 366 |
| 다른 검사의 합격을 이어받음 | 207 | 207 |
| 불량이라는 의견이 유효함 | 3,815 | 3,815 |
| 기록만으로 합격을 확인할 수 없음 | 153 | 2,442 |

## 여덟 가지 수정과 확인 사례

[독립 검토에서 찾은 사례](../../backend/tests/test_crosscheck_upgrade_merge_2026_12_28.py)를 일반 시험으로 바꾸었습니다. 아래 번호는 [검토 보고서](crosscheck-upgrade-merge-2026-12-28.md)의 번호와 같습니다.

1. **사진의 판정 이력.** 복구할 검사 기록에서 검사 화면과 같은 방법으로 판정을 구합니다. 예전 기록에서 확정 내용을 알 수 없거나, 의견이 엇갈리거나, 판정이 취소되어 재검인 세 사진 모두 합격 폴더에서 뺍니다. 모든 버전에서 사진의 이력 때문에 재검인데 남는 사본은 0장입니다. 기준 변경, 당시 합격 근거 누락, 다른 사진에서 발견한 놓침처럼 프로젝트나 모델 전체에 걸린 보류는 되돌린 버전이 시작할 때 확인합니다.
2. **검사 파일이 없는 사진.** 결정 기록만 남아도 그 기록으로 합격을 내보내도 되는지 확인합니다. 판정을 되돌린 사유가 없거나 현장 표본 지정 기록이 손상된 두 경우에 재검으로 옮깁니다.
3. **같은 파일에 다른 내용을 저장한 경우.** 먼저 합격 폴더에서 뺀 뒤 판정한 사진과 내용을 대조합니다. 다르면 빈 이름으로 보관하고 화면 출력과 목록에 그 경로를 적습니다. 파일 크기가 같고 목적지에 같은 이름의 파일이 있어도 두 파일이 모두 남습니다. 파일 번호와 내용이 모두 다른 파일은 합격 폴더에서 건드리지 않고 알립니다.
4. **복구 도중 중단.** 사본의 새 위치를 기록한 뒤에만 작업을 마쳤다고 적습니다. 파일을 옮긴 직후, 새 위치를 기록한 직후, 완료 사실을 적은 직후에 각각 프로그램을 끊었습니다. 두 기록 모두 쓰기 전에 멈춘 경우에는 파일 번호와 내용을 대조하고 새 위치를 다시 기록합니다. 이어서 실행하면 두 사본 모두 불합격 폴더에 한 장씩 있고 되돌린 기록에도 새 위치가 남습니다.
5. **설명 지도 열람 이력.** 지도를 열어 본 기록은 설정 변경으로 묻지 않습니다. 기록 이름을 상수로 두고 처음 쓸 때 목록을 만드는 방식도 설정 목록 검사에서 찾는지 확인합니다.
6. **되돌리면 풀리는 보류와 학습 제한.** 운영 모델 지정 뒤 파일이 바뀐 경우, 불합격 기록을 사진과 연결하지 못한 경우, 검사 기록을 읽지 못한 경우와 GPU 선택·동시 학습 수 변경을 각각 한 줄로 알립니다. 네 가지가 함께 있을 때 네 줄이 나오며 두 버전이 같은 항목은 제외합니다.
7. **판정하지 못한 사진.** 열 장 중 한 장을 양쪽 모두 읽지 못하면 같은 판정은 아홉 장입니다. 이전 버전만 답을 내지 못하고 새 버전이 불합격 또는 재검으로 판정하면 변화 한 장으로 세고 ‘판정 없음 → 불합격’ 또는 ‘판정 없음 → 재검’으로 표시합니다.
8. **빠진 프로젝트와 자동 합격 확인.** 운영 모델이 있는데 프로젝트 표시 파일이 없으면 폴더 이름을 알리고 대조를 멈춥니다. 이전 버전에 확인 기능이 없던 경우는 계속합니다. 그 밖에 이전 버전에서 확인이 실패하거나 새 버전의 답이 없으면 ‘자동 합격을 허용하는지 확인하지 못했습니다.’라고 알리고 관리자 승인 전까지 전환을 막습니다. 사진 대조 결과는 그대로 볼 수 있습니다.

## 실행 범위

검토 자료 두 파일을 그대로 가져온 커밋은 `2234bd936`, 여덟 항목을 고친 커밋은 `91f01a69d`, 파일을 옮긴 직후 멈춘 경우까지 확인한 커밋은 `9ebe11e45`입니다. 아래 수치에는 같은 시험을 다시 실행한 결과가 있으므로 합산하지 않았습니다.

| 실행 위치 | 범위 | 결과 |
| --- | --- | --- |
| 개발 서버 mvr | 수정 중 검토 사례·설정·과거 기록·두 번째 확인 대기 사본 4개 파일 | 222건 통과 |
| 개발 서버 mvr | 91f01a69d 공개 시험에서 제외된 관련 파일 6개 | 124건 통과, 기존 예상 실패 10건 |
| 개발 서버 mvr | 9ebe11e45 위 6개와 사본 복구·발견한 사본·백업 항목·판정 대조 4개 파일 | 238건 통과, 기존 예상 실패 10건 |
| 개발 서버 mvr | 9ebe11e45 설정과 과거 기록 2개 파일 | 108건 통과 |
| 개발 서버 mvr | 웹 형식 검사, 코드 검사, 단위 시험 | 검사 통과, 331개 파일 2,986건 통과 |
| 개발 서버 mvr | 팀 서버 관리 3건과 임시 화면 시험 1건, 모의 서버 관리 6건, 실제 서버 백업 상태 9건 | 각각 4건, 6건, 9건 통과 |
| 호스팅 시험 mvg | 91f01a69d 실행 52292645841 | 최종 코드 시험을 제출해 4개 묶음 중 3개 취소. 결과가 남은 시험만 3,188건 통과, 예상 실패 51건, 2건 건너뜀, 실패 0건 |
| 호스팅 시험 mvg | 9ebe11e45 실행 52298846667 | 아래 86개 파일을 요청했으며 결과 대기 중 |

개발 서버에서 나온 예상 실패는 모두 `test_crosscheck_rounds_sixth_2026_12_26.py`에 원래 표시된 경우입니다. 이번 검토 파일에는 예상 실패가 없습니다. 처음 기록 수를 집계할 때 `backend/tests/test_upgrade_opinions_corpus.py::test_return_reasons_on_the_earlier_inspection_passes` 한 건은 이전 수치와 달라 실패했습니다. 기존 수치와 수정한 수치를 모두 검사하도록 바꾼 뒤 통과했습니다. 기본 파이썬 명령이나 병렬 실행 옵션을 찾지 못해 시험이 시작되지 않은 경우도 두 번 있었습니다. 이후 설치된 백엔드 환경에서 한 번에 한 프로세스로 실행했습니다.

응답에 새 차단 이유를 추가한 뒤 개발 서버에서 두 형식 생성기를 실행했습니다. 팀 서버에 임시 대조 보고서를 저장하고 **관리 → 저장 공간 → 업그레이드 전후 판정 대조**를 열어 1366×768과 1920×1080에서 원본 크기로 확인했습니다. 기록이 없을 때의 안내와 손상된 보고서 1건 경고가 구별됩니다. 사진 20장 중 18장을 대조한 예에서 나머지 두 장은 변화 1장과 대조하지 못한 1장으로 보였습니다. 승인 문구와 새 차단 사유, 각 사진의 전후 판정이 두 크기 모두에서 잘리지 않았습니다. 화면 파일은 저장소 밖에 두었습니다.

웹 시험은 `web/e2e-team/server-care.spec.ts`, 임시 화면 시험, `web/e2e/server-care.spec.ts`, `web/e2e-http/backup-status.spec.ts`를 실행했습니다. 시험용 팀 서버와 로그인 제공자, 브라우저, 웹 서버, 백엔드, 형식 생성기와 시험 실행기를 모두 종료했습니다. 작업 폴더에서 실행 중인 프로세스와 시험용 포트에 남은 서버가 없음을 확인하고 개발 서버의 작업 폴더와 임시 폴더를 정리했습니다. 호스팅 시험 진행을 확인하던 로컬 명령도 종료했습니다. 마지막 호스팅 시험은 계속 진행 중이며 실제 설치를 되돌리는 시험도 여기에 포함됩니다.

개발 서버의 최종 두 시험을 합치면 12개 파일에서 346건 통과, 10건 예상 실패, 건너뜀과 실패는 각각 0건입니다. 전체 백엔드 시험은 실행하지 않았습니다. 통합한 뒤 한 번 실행합니다.

### 백엔드 시험 파일

경로는 모두 `backend/tests/` 아래입니다. 개발 서버에서만 실행한 파일은 다음과 같습니다.

```text
test_crosscheck_deletion_2026_12_24.py
test_crosscheck_deletion_recheck_2026_12_24.py
test_crosscheck_deletion_recheck_2_2026_12_24.py
test_crosscheck_rounds_sixth_2026_12_26.py
test_crosscheck_upgrade_merge_2026_12_28.py
test_review_security_third_ft_upgradecmp_1_2026_12_22.py
```

다음 86개 파일은 호스팅 시험에 보냈습니다. 이 중 `test_return_copies_2026_12_24.py`, `test_return_copy_findings.py`, `test_team_contents_names_2026_12_23.py`, `test_upgrade_comparison.py`, `test_upgrade_changes_2026_12_23.py`, `test_upgrade_opinions_corpus.py`는 최종 코드로 개발 서버에서도 실행했습니다. 수정 중에는 `test_return_waiting_pass_2026_12_24.py`도 개발 서버에서 실행했습니다.

```text
test_acceptance_rollback_2026_12_22.py
test_carried_decisions.py
test_compare_readings.py
test_copy_folder_mark_2026_12_24.py
test_copy_folders_follow_2026_12_23.py
test_copy_moves_2026_12_24.py
test_copy_notices_are_told_2026_12_25.py
test_copy_receipts_2026_12_22.py
test_copy_retention_2026_12_22.py
test_crosscheck_admin_copy_folders_2026_12_23.py
test_crosscheck_allowed_folders_round2_2026_12_22.py
test_crosscheck_allowed_folders_round3_2026_12_22.py
test_crosscheck_deploy_2026_12_22.py
test_crosscheck_existing_verdictout_2026_12_22.py
test_crosscheck_explain_2026_12_20.py
test_crosscheck_explain_round2_2026_12_22.py
test_crosscheck_held_2026_12_28.py
test_crosscheck_join_2026_12_23.py
test_crosscheck_join_recheck_2026_12_23.py
test_crosscheck_join_recheck_2_2026_12_23.py
test_crosscheck_join_recheck_3_2026_12_23.py
test_crosscheck_line_server_2026_12_22.py
test_crosscheck_paths.py
test_crosscheck_verdict_round5_2026_12_22.py
test_crosscheck_verdict_round6_2026_12_22.py
test_deleted_reject_2026_12_23.py
test_earlier_good_name_by_a_photo_2026_12_26.py
test_ended_basis_compares_at_once_2026_12_25.py
test_ended_copies_leave_first_2026_12_25.py
test_evaluation_files_2026_12_25.py
test_evaluation_orientation_2026_12_22.py
test_evaluation_sheet_basis.py
test_evaluation_sheets.py
test_every_shared_reason_ends_in_a_round_2026_12_25.py
test_first_opinion_reader_2026_12_23.py
test_gpu_pool.py
test_held_files_2026_12_27.py
test_interrupted_copies_2026_12_23.py
test_join_admin_2026_12_26.py
test_join_copy_folders_2026_12_23.py
test_join_repaired_copies_2026_12_24.py
test_last_question_before_a_copy_2026_12_25.py
test_line_join_2026_12_23.py
test_manual_earlier_copies_2026_12_25.py
test_map_content_2026_12_23.py
test_model_fingerprint_2026_12_22.py
test_names_of_deleted_labels_2026_12_25.py
test_no_project_waits_for_another_2026_12_25.py
test_notice_follow_2026_12_23.py
test_one_project_stops_no_start_2026_12_23.py
test_one_verdict_at_every_exit.py
test_pass_copy_place_2026_12_22.py
test_pass_copy_publications_2026_12_22.py
test_per_verdict_copy_files_2026_12_23.py
test_queue_in_parts_2026_12_25.py
test_quiet_ledger_2026_12_23.py
test_record_recovery_2026_12_23.py
test_released_folder_copies_2026_12_22.py
test_replaced_copy_2026_12_25.py
test_return_copies_2026_12_24.py
test_return_copy_findings.py
test_return_unknown_copies_2026_12_25.py
test_return_waiting_pass_2026_12_24.py
test_review_claude_allowed_folders_2026_12_22.py
test_review_verdict_fixes_2026_12_18.py
test_review_verdict_third_2026_12_19.py
test_rollback_set_aside_2026_12_22.py
test_round6_cut_2026_12_23.py
test_server_setup.py
test_storage_waits_2026_12_24.py
test_team_assistant.py
test_team_restore_decisions.py
test_team_restore_receipts.py
test_unmatched_records_2026_12_23.py
test_unreadable_action_2026_12_25.py
test_unreadable_files_2026_12_24.py
test_unsupported_good_2026_12_24.py
test_upgrade_changes_2026_12_23.py
test_upgrade_comparison.py
test_upgrade_first_start_2026_12_23.py
test_upgrade_opinions_corpus.py
test_upgrade_return_2026_12_22.py
test_upgrade_return_losses_2026_12_24.py
test_upgrade_settings_2026_12_22.py
test_verdict_round5_fixes_2026_12_22.py
test_team_contents_names_2026_12_23.py
```
