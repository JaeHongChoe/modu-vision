# 간헐 실패 12건 재현 결과 (2026-12-26)

12건 중 제품 결함을 재현한 항목은 F34입니다. 사용자가 학습 완료를 보고 다음 예상 시간을 조회해도 방금 끝난 학습이 빠질 수 있습니다. 제품 코드와 합격 기준은 변경하지 않았습니다.

| 항목 | 원인과 재현 | 조치 | 검증 |
|---|---|---|---|
| F23 | 첫 발송을 0.65초 늦추자 2초 간격을 3초로 반올림했습니다. | 발송 모듈의 시계만 다음 예약 시각으로 옮기고 시도 횟수와 간격을 정확히 검사합니다. | mvr 20/20 통과 |
| F24 | 대조 스레드를 잡아 두자 두 번째 사진 조회에서 503 `upgrade_check_running`을 받아 `items`가 없었습니다. | 복구 후 조회만 해당 응답에 한해 최대 30초 재시도합니다. 첫 재검 판정과 쓰기 요청은 그대로 검사합니다. | mvr 20/20 통과 |
| F26 | 다른 스레드에서 빈 JSON을 읽자 문서 파싱 횟수가 2가 됐습니다. | 주석 모듈에서 해당 문서를 읽은 횟수만 셉니다. | mvr 20/20 통과 |
| F27 | 반복 작업의 대기 한도를 0으로 줄이고 이동을 보류하자 재검 목록이 비었습니다. | 복사 폴더 시험 두 파일에서 같은 회차의 이동이 끝날 때까지 기다립니다. | mvr 20/20 통과 |
| F31 | 고정 기한은 진행 중에도 끝납니다. 가상 시계에서 30초마다 진행해 700초에 끝나는 작업이 600초 기한을 넘겼습니다. | 진행 표시가 최근 2분 안에 바뀔 때만 원래 기한의 4배까지 기다립니다. | mvr 가상 시계 20/20 통과. 정체와 상한 초과도 확인했습니다. 실제 장시간 실패 원인은 추정입니다. |
| F32 | 다른 프로젝트에서 메타데이터를 읽자 이 시험 폴더에 `catalog.sqlite`가 생겨 삭제 이력에 `deletedReview`가 빠졌습니다. | 현장 근거 시험 7개에서 각 프로젝트의 실제 v2 폴더를 씁니다. | mvr 20/20 통과 |
| F34 | 작업 조회와 예측 속도 측정이 모두 종료 기록 전에 끝나면 이후 예상 시간에 해당 학습이 빠집니다. 작업을 다시 읽으면 복구됩니다. | 종료 시각이 있는 작업의 계산 검사는 유지하고, 누락만 엄격한 예상 실패로 분리했습니다. | mvr 20/20 예상 실패 |
| F35 | 분류는 이름표별 색이 같아 3회 중 2회, 분할·검출은 배경에도 불량이 그려져 시드 2에서 각각 1회씩 `NothingLearned`로 끝났습니다. | 두 색을 구분하고 배경에서는 불량을 지웠습니다. 8회 학습하고 영역 시험은 재현 시드 2를 유지합니다. | mvr CPU의 pytest 한 프로세스에서 세 시험 각각 20/20 통과 |
| F36 | 같은 모델의 승인 해제 이력이 남아 해제 시험부터 실행하면 3회 모두 실패했습니다. | 빈 이력과 기준 변경을 검증하는 시험에 별도 프로젝트와 모델을 씁니다. | mvr 두 순서 각 3회, 12건 통과 |
| F37 | 첫 세 부품에서 준비 후 0.1초씩 멈추자 신호 없이 보관한 사진이 뒤의 6개 부품에 연결됐습니다. | 촬영 신호가 늘었을 때만 사진을 주고받습니다. 처리 간격과 검사 조건은 유지했습니다. | mvr 20/20 통과 |
| F38 | 세 번째 조회의 여유 공간만 1바이트 줄여도 차이로 잡혔습니다. | 프로젝트 `/disk-usage` 성공 응답의 `freeBytes`만 비교에서 빼고 음이 아닌 정수인지 확인합니다. | mvr 20/20 통과 |
| F40 | 호스팅 실행 51895921152에서 로그아웃 직후 이전 주소를 읽었습니다. 로그인 제목이 주소 교체보다 일찍 나타난 것으로 추정합니다. | 문서 검사 전에 `/`로 이동할 때까지 기다립니다. 뒤로 가기는 이동 중에 안내가 나오고 이동한 뒤에 ‘오늘’이 표시돼 원래 검사를 유지했습니다. | mvg team 51898885704, `signin.spec.ts` 17건 통과, 1건 건너뜀 |

## 남은 사항

- mvg http 51894131836에서 `training`과 `training-rounds`의 수정 대상은 모두 통과했습니다. 전체 4건 통과, 오류 1건입니다. `training-rounds.spec.ts`에서 수정하지 않은 시험인 **남길 회차가 없는 학습은 실패로 끝나고, 학습 화면과 오늘 화면이 까닭과 할 일을 말한다**에서 ‘할 일 접기’를 누를 때 표의 `td.history-result`가 클릭을 가로챘습니다(125행). 학습 대기와 별개인 이 문제는 남아 있습니다.
- F34는 종료 기록을 남기는 시점에 소요 시간도 저장하거나, 두 기록이 준비된 뒤 완료를 알려야 합니다. 재현 시험은 `backend/tests/test_api_v2.py::test_estimate_after_done_before_the_ledger_commits`입니다.
- F26과 F32는 다른 스레드가 시험 중에 같은 모듈을 쓰면 재현됩니다. 최초 실패 때 어느 시험이 스레드를 남겼는지는 확인하지 못했습니다. `store.v2_dir`을 일괄 교체하는 다른 시험 파일은 `test_inspection_throughput_equivalence.py`, `test_server_setup.py`, `test_crosscheck_mutation_2026_12_17.py`와 존재하지 않는 경로를 쓰는 `test_segmentation_timing_session.py`입니다.
- `backend/conftest.py`는 이미 예측 속도 측정과 판정 반영을 기다립니다. 대조·복사·평가 작업은 별도입니다. 서버가 소유한 작업만 추적해 종료 시 회수하면 진행 중인 작업의 남은 시간만큼 더 걸립니다. 기존 서버 종료 대기는 최대 5초이며, 스레드 풀과 여러 시험이 공유하는 서버까지 일괄 종료할 수는 없습니다. 전체 비용은 측정하지 않았고 공통 설정은 변경하지 않았습니다.

## 검증 범위

`221e94787`에서 시작한 첫 브랜치에는 F35를 제외한 항목을 반영했습니다. F35 전체와 F31 중 `training`·`training-rounds` 두 파일은 `cbd3ca2d5`에서 따로 작업한 `d7743ff83`에만 있습니다.

- mvr에서 F23·F24·F26·F27·F32·F34의 시험 파일 7개와 도우미를 직접 쓰는 5개를 함께 실행했습니다. 621건 통과, 기존 4건과 F34 1건은 예상 실패입니다. 추가 파일은 `test_crosscheck_join_recheck_{2,3}_2026_12_23.py`, `test_deleted_reject_2026_12_23.py`, `test_line_join_2026_12_23.py`, `test_join_repaired_copies_2026_12_24.py`입니다.
- mvg pytest 51881609584에서 최초 7개 파일은 432건 통과, F34 1건 예상 실패입니다. mvg pytest 51892170931에서 `test_acceleration.py`, `test_first_opinion_unseen_2026_12_22.py`, `test_review_claude_guard_2026_12_22.py` 세 파일은 127건 통과, 1건 건너뜀입니다.
- mvg http 51879292530에서 enhancement, journey, operation, sf-train, status-reads, training-curves는 38건 통과, 1건 건너뜀입니다.
- mvr에서 `integrations/tests/test_collector.py`는 78건 통과, 11건 건너뜀입니다.
- mvr에서 두 번째 브랜치의 `test_patch_classification.py`는 15건 통과, 호스팅에서 제외된 `test_review_security_third*.py` 5개 파일은 17건 통과, 기존 2건 예상 실패입니다.
- mvr에서 웹 타입 검사와 린트가 모두 통과했습니다. 단위 시험은 F40을 추가하기 전 첫 브랜치에서 2,389건, 두 번째에서 2,366건 통과했습니다.
- mvr에서 첫 브랜치의 위 세 파일과 호스팅 제외 파일 7개를 합쳐 150건 통과, 1건 건너뜀, 기존 3건 예상 실패입니다. 이 중 제외 파일은 23건 통과, 기존 3건 예상 실패입니다.
- 따로 적은 오류 외에 수정 후 실행한 대상에서 실패는 없었습니다. 전체 백엔드와 나머지 브라우저 시험은 실행하지 않았습니다. 시작한 시험과 서버는 모두 종료됐고 작업 폴더와 임시 폴더를 쓰는 잔여 프로세스가 없어 `mvr --drop`으로 정리했습니다.

<details>
<summary>수정 전 재현한 시험과 중간 점검</summary>

호스팅 실행 51895921152에서 보고된 F40은 `signin.spec.ts`의 **manager 다음에 같은 브라우저로 로그인한 viewer은(는) 오늘에서 시작하고 앞사람의 화면을 보지 않는다**입니다.

아래는 mvr에서 실패한 시험입니다. 반복 시험의 숫자는 임시 매개변수입니다. F34는 자동 속도 측정까지 기다리기 전 중간 점검에서 예상과 달리 두 번 통과했습니다. 두 조회가 모두 먼저 끝나도록 순서를 고정한 뒤에는 20회 모두 소요 시간만 누락됐습니다.

```text
backend/tests/test_join_copy_folders_2026_12_23.py::test_a_file_elsewhere_in_a_folder_that_was_never_recorded_is_not_followed_out_of_the_pass_folder
backend/tests/test_record_recovery_2026_12_23.py::test_a_row_that_becomes_no_text_while_the_server_runs
backend/tests/test_service_s3_01_annotations.py::test_a_coco_document_is_parsed_once_for_every_image
backend/tests/test_alert_mail.py::test_failed_alerts_follow_the_webhook_retry_rules
backend/tests/test_field_evidence.py::test_a_deleted_legacy_run_preserves_blocked_counts_but_never_suggests_reopening
backend/tests/test_api_v2.py::test_duration_estimate_uses_finished_matching_run
backend/tests/test_patch_classification.py::test_search_and_inspection[2]
backend/tests/test_patch_classification.py::test_search_and_inspection[0]
backend/tests/test_patch_classification.py::test_region_journey[2-segmentation]
backend/tests/test_patch_classification.py::test_region_journey[2-detection]
backend/tests/test_first_opinion_unseen_2026_12_22.py::test_a_first_opinion_changes_no_verdict_or_number_by_who_reads[review-inspector-OK]
backend/tests/test_acceleration.py::test_a_passed_measurement_cannot_be_applied_and_is_outdated_by_a_new_criterion[1]
backend/tests/test_acceleration.py::test_a_passed_measurement_cannot_be_applied_and_is_outdated_by_a_new_criterion[3]
backend/tests/test_acceleration.py::test_a_passed_measurement_cannot_be_applied_and_is_outdated_by_a_new_criterion[5]
integrations/tests/test_collector.py::test_software_triggered_camera_that_stays_one_photo_behind_is_never_verified
backend/tests/test_api_v2.py::test_estimate_after_done_before_the_ledger_commits[2]
backend/tests/test_api_v2.py::test_estimate_after_done_before_the_ledger_commits[7]
```

</details>
