# 저장 평가와 모델 파일 대조 (2026-12-28)

1. 저장한 평가를 `stored_results`에서 확인합니다. 읽지 못하면 결과표와 보고서 카드에 ‘알 수 없음’을 표시합니다. 판정에 쓰는 원본이 손상되면 재평가 요청을 409로 거절합니다. 과거 사본만 손상됐다면 확인할 수 있는 미검 기록을 남긴 채 다시 평가할 수 있습니다. 손상으로 합격을 보류할 때 불량을 적게 찾았다고 안내하지 않습니다.
2. 분류·이상 탐지·위치 검출·영역 분할 모두 평가 때와 파일이 다르면 ‘평가 미측정’으로 표시하고 오늘에서 결과 확인으로 안내합니다. 지정 사유가 없으면 422로 거절하고, 사유를 입력하면 200으로 응답합니다. 지정해도 단일 사진, 폴더, 실시간 검사와 복사본, 라인과 재요청은 재검이며 패키지에도 자동 합격 보류를 기록합니다. 측정한 파일을 알 수 없는 경우는 기존 규칙을 유지합니다.
3. 검출기 폴더 밖에 보관한 평가는 측정 당시의 모델과 기준값이 일치할 때만 사용합니다. 목록과 오늘은 필요한 평가를 별도 작업에 맡깁니다. 파일 대조가 끝나기 전에 이미 보관한 평가를 새로 만들지 않습니다. 라인 요청은 이 평가를 시작하지 않습니다.
4. 네 종류 모두 결과 카드가 ‘검사 부적합’이면 지정 사유를 받습니다. 나중에 검사 영역을 바꿔도 평가 당시 영역으로 판단합니다. 기존 공통 안내를 그대로 썼습니다.
5. 시험용 학습 기록에 측정 파일과 사진 방향을 남기고, 검출 결과의 사진별 수와 합계를 맞췄습니다. 분류 후보의 `defects` 누락은 방향 기록이 없어 다시 판정하다가 실패한 경우였습니다. 사진 한 장이라도 판정하지 못하면 실패 수를 남기고 전체 불량 수와 놓친 수를 확정하지 않는 동작도 확인했습니다.

목록 요청은 가중치를 열지 않습니다. 저장한 파일 지문을 먼저 비교합니다. 윈도우 외 환경에서는 모든 파일의 변경 시각이 기록보다 이르면 그대로 표시합니다. 나머지는 서버의 한 스레드가 한 모델씩 확인합니다. 첫 화면에는 교체 사실이 바로 반영되지 않을 수 있습니다. 지정·결과 확인·검사는 직접 대조합니다. 지문은 최근 1,024개를 보관하고 읽지 못한 파일은 변경될 때까지 다시 요청하지 않습니다.

## 확인한 범위

최종 코드 `1d4fe2a0d0`에서 관련 백엔드 257개 파일을 두 차례의 공개 시험 결과와 대조했습니다. 누락된 파일은 없습니다. 두 실행 합계는 통과 9,550건, 실패 32건, 예상 실패 121건, 건너뜀 74건입니다. 실패 32건은 모두 다른 작업에서 고치는 시험 대역의 `bound` 인수 누락입니다.

- mvg pytest 52257747748에서 8,921건 통과, 32건 실패, 113건 예상 실패, 69건 건너뜀입니다. 별도로 `integrations/tests/test_soak.py`를 수집할 때 `gateway` 모듈을 찾지 못해 한 묶음이 실행되지 않았습니다.
- 빠진 백엔드 16개 파일은 mvg pytest 52275627512에서 629건 통과, 8건 예상 실패, 5건 건너뜀입니다. `test_soak.py`와 `test_replay.py`는 개발 서버의 게이트웨이 시험 환경(mvr)에서 7건 모두 통과했습니다. 아래 점검은 위 합계에 더하지 않았습니다.


- 개발 서버(mvr)에서 손상된 평가와 보고서 관련 137건 통과, 네 종류의 검사 경로와 시험 자료 수정 후 78건 통과·예상 실패 3건, 목록·검출기 별도 보관·교차 점검 31건 통과·예상 실패 3건입니다. 실행 사이에 중복된 사례가 있습니다.
- mvr의 팀 서버 화면 시험 1건 통과. 1366×768과 1920×1080에서 오늘, 모델 목록, 지정 창, 결과 확인을 원래 크기로 보았습니다. 손상 안내와 교체 안내, 이전 평가 수치, 지정 사유 입력란과 비활성 버튼, 지정 이력이 없는 상태를 확인했습니다.
- mvg web 52247256948에서 타입 검사·린트·단위 시험·빌드가 모두 통과했습니다.
- mvr에서 타입 검사·린트와 단위 시험 2,965건이 통과했습니다. HTTP 화면 16개 파일은 조정자 변경 전후에 각각 125건 통과했습니다.
- mvg pytest 52248299804에서는 8,839건 통과, 34건 실패, 90건 예상 실패, 67건 건너뜀입니다. 이 중 23건은 다른 작업에서 수정 중인 `bound` 인수 누락입니다. 과거 사본 손상 9건, 점수 파일 교체 1건, 보류 사유 등록 1건은 수정했습니다. 측정 파일을 모르는 구버전의 점수 변경과 파일을 아는 모델의 점수 변경을 나눠 확인했습니다.
- 조정자가 보낸 `95165e18dd`를 반영했습니다. 목록에서 시작하는 작업과 실패 표시, 외부 보관 평가 대기, 보류 사유 등록, 늦게 도착한 라인 불합격의 원본 사진 연결(F5)을 포함합니다. 조정자가 알려 준 시험 대역 두 줄을 개발 서버 사본에만 적용한 뒤 위 6개 파일을 mvr에서 다시 실행해 423건 통과·예상 실패 11건을 확인했습니다. 이 재실행은 `mv_free_apps`를 끄고 진행했습니다.
- mvr 최종 점검에서 비공개 교차 점검 5개 파일, 목록·재학습 안내·평가 작업·설명 접근과 손상 후 재평가 거절 사례 189건 통과·예상 실패 14건입니다.
- mvr에서 공개 시험에서 제외한 나머지 11개 파일은 31건 통과·예상 실패 2건입니다. 격리된 CPU 학습 환경으로 `test_v2_training_options.py` 전체 52건이 통과했습니다. API 형식 두 종류와 도우미 범위 생성기의 `--check`도 모두 통과했습니다.

전체 백엔드 시험은 통합 단계에 남겼습니다. F4·F7은 담당 작업의 예상 실패로 두었고 F8도 이번 범위에서 제외했습니다. 개발 서버에서 시작한 시험과 웹·팀 서버가 끝난 뒤 프로세스 목록을 확인했습니다. 확인용 셸 외에 남은 프로세스가 없어 `mvr --drop`으로 작업 폴더를 정리했습니다.

<details>
<summary>두 번의 공개 시험에서 실패한 사례 32건 (최종 실행에서는 모두 bound 인수 누락)</summary>

```text
backend/tests/test_crosscheck_labelask_2026_12_22.py::test_empty_draft_preserves_evaluation_truth[detection]
backend/tests/test_crosscheck_labelask_2026_12_22.py::test_empty_draft_preserves_evaluation_truth[segmentation]
backend/tests/test_crosscheck_labelask_2026_12_22.py::test_legacy_defect_to_good_is_not_a_cosmetic_rename
backend/tests/test_crosscheck_labelask_2026_12_22.py::test_miss_stays_in_the_denominator[bulk-clear]
backend/tests/test_crosscheck_labelask_2026_12_22.py::test_miss_stays_in_the_denominator[bulk-delete]
backend/tests/test_crosscheck_labelask_2026_12_22.py::test_miss_stays_in_the_denominator[clear]
backend/tests/test_crosscheck_labelask_2026_12_22.py::test_miss_stays_in_the_denominator[delete]
backend/tests/test_crosscheck_labelask_2026_12_22.py::test_miss_stays_in_the_denominator[exclude]
backend/tests/test_crosscheck_labelask_2026_12_22.py::test_missed_region_remains_until_agreement[evaluation-detection]
backend/tests/test_crosscheck_labelask_2026_12_22.py::test_missed_region_remains_until_agreement[evaluation-segmentation]
backend/tests/test_crosscheck_labelask_2026_12_22.py::test_original_survives_request_split_change_restore_and_export
backend/tests/test_crosscheck_labelask_2026_12_22.py::test_rename_after_agreement_preserves_both_people
backend/tests/test_crosscheck_labelask_2026_12_22.py::test_restored_and_confirmed_is_accounted_for
backend/tests/test_good_label_waiting_2026_12_24.py::test_the_miss_stays_a_defect_until_two_people_settle_it
backend/tests/test_label_requests.py::test_a_previous_evaluation_that_cannot_be_read_stops_no_new_one
backend/tests/test_missed_evidence.py::test_a_good_label_changed_before_the_record_existed_can_be_confirmed_by_two
backend/tests/test_missed_evidence.py::test_a_miss_whose_marks_cannot_be_read_stays_a_miss_and_is_not_learned[DELETE FROM missed_truths]
backend/tests/test_missed_evidence.py::test_a_miss_whose_marks_cannot_be_read_stays_a_miss_and_is_not_learned[UPDATE missed_truths SET body='[]']
backend/tests/test_missed_evidence.py::test_a_miss_whose_marks_cannot_be_read_stays_a_miss_and_is_not_learned[UPDATE missed_truths SET body='{"label": 7}']
backend/tests/test_missed_evidence.py::test_a_miss_whose_marks_cannot_be_read_stays_a_miss_and_is_not_learned[UPDATE missed_truths SET body='{']
backend/tests/test_missed_evidence.py::test_a_miss_whose_marks_cannot_be_read_stays_a_miss_and_is_not_learned[UPDATE missed_truths SET body=CAST(x'7B22FF227D' AS TEXT)]
backend/tests/test_missed_evidence.py::test_a_recorded_miss_without_its_picture_counts_as_a_miss
backend/tests/test_missed_evidence.py::test_a_result_row_that_cannot_be_read_stops_no_save_and_hides_no_other_miss
backend/tests/test_missed_evidence.py::test_a_text_that_is_not_utf_8_stops_no_reading_and_ends_no_miss[body]
backend/tests/test_missed_evidence.py::test_a_text_that_is_not_utf_8_stops_no_reading_and_ends_no_miss[kind]
backend/tests/test_missed_evidence.py::test_a_text_that_is_not_utf_8_stops_no_reading_and_ends_no_miss[model]
backend/tests/test_missed_evidence.py::test_a_text_that_is_not_utf_8_stops_no_reading_and_ends_no_miss[photo]
backend/tests/test_missed_evidence.py::test_a_text_that_is_not_utf_8_stops_no_reading_and_ends_no_miss[pixels]
backend/tests/test_missed_evidence.py::test_a_text_that_is_not_utf_8_stops_no_reading_and_ends_no_miss[sha256]
backend/tests/test_missed_evidence.py::test_a_text_that_is_not_utf_8_stops_no_reading_and_ends_no_miss[source]
backend/tests/test_missed_evidence.py::test_a_text_that_is_not_utf_8_stops_no_reading_and_ends_no_miss[truth]
backend/tests/test_missed_evidence.py::test_marks_that_cannot_be_read_hold_a_detection_photo_out_of_the_training
```

</details>

<details>
<summary>첫 실행에서만 실패한 사례 2건</summary>

```text
backend/tests/test_evidence_outlook.py::test_every_reason_of_the_gate_has_a_sentence
backend/tests/test_listed_use.py::test_score_file_without_catalogue_change
```

</details>
