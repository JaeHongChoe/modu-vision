# 평가 대역 정리 2: 남은 시험 파일 열두 개

2026년 12월 29일. 출발점 `b6e8be7de7`. 규칙 번호: ① 여섯 근거가 모두 확인된 평가만 합격을 연다 ② 바뀐 것이 확인됐거나 측정 파일을 모를 때만 이전 수치라고 한다 ③ 빠짐없는 새 평가는 모든 곳에서 현재 평가다(합격은 재학습까지 보류) ④ 파일을 읽는 동안 목록은 ‘확인 중’이다 ⑤ 모델 파일이 없으면 평가를 거절한다.

|시험 파일 (`backend/tests/`)|전 → 지금 (규칙)|규칙을 일부러 깼을 때|통과|
|---|---|---|---|
|`test_day_one_calibration`|기록 없는 모델의 예상 → 학습을 마친 모델의 예상, 기대값 그대로 (②)|3건 실패|74|
|`test_hold_reasons_across_paths`|위와 같음 (②)|2건 실패|22|
|`test_ended_name_of_the_good_label_2026_12_26`|삭제 뒤 이유 없이 사람에게 → 사진 이동을 알리고 합격 후보 보류 (①)|6건 실패|27|
|`test_earlier_good_name_by_a_photo_2026_12_26`|이전 버전의 합격이 처음부터 막힘 → 업데이트 전에는 합격, 시작한 뒤 ‘사진 4장’ 변경으로 보류 (①)|1건 실패|31|
|`test_single_photo_door_2026_12_25`|기대값 그대로, 제품을 고침: 검사 영역만 바뀌면 그 이유를 말함 (①)|5건 실패|63|
|`test_api_v2_reports`|분류 보고서의 평가 기록을 실제로 남김. 이전 평가의 보고서 1건 추가 (②)|추가한 1건 실패|43|
|`test_api_v2_report_cover`|이름표 수정 뒤에도 당시 수치 → ‘다시 평가 필요’, 당시 수치는 이전 기록 표에 (②)|1건 실패|54|
|`test_papers_first_page_2026_12_24`|당시 수치에 꼬리표 → 수정하면 ‘다시 평가 필요’, 새로 평가하면 그 날짜의 수치 (②③)|1건 실패|67|
|`test_listed_files_2026_12_28`|모든 모델 파일을 읽음 → 교체한 모델 하나만 읽음 (④)|5건 실패|11|
|`test_acceptance_object_ids`|읽는 중의 답과 읽은 뒤의 답을 비교 → 다 읽은 뒤 비교. 차이는 파일 읽기뿐이었음 (④)|기다리지 않으면 1건 실패|1|

추가로 받은 두 파일:
- `test_orientation_check_in_background_2026_12_23` (19 통과): 앞 작업의 대역이 대부분 해결했다. 남은 1건은 새 평가의 수치를 보여 주도록 바꿨다(③). 새 평가를 무시하면 1건 실패한다.
- `test_model_without_the_good_class_2026_12_26` (35 통과): 두 원인이 다 맞았다. 시험은 학습 뒤 역할 설정이 사라지는 불가능한 상태를 만들었다. 제품은 지정한 양품 이름만 비교해, 지정이 없던 프로젝트에서 다른 이름을 양품으로 정해도 몰랐고, 쓰던 이름을 업데이트가 적기만 해도 ‘양품이 바뀌었다’고 했다. 실제로 쓰는 양품끼리 비교하게 고치고 양쪽을 시험했다. 고치기 전 방식이면 2건 실패한다.

## 제품에서 고친 것
- 검사 영역 이유: 순서는 `field_evidence.route`에서 사라졌다. 영역이 바뀌면 저장 수치가 비고, 현장 근거 확인이 먼저 일반 이유로 보류했다. `designation.held_reason`, `inspection.pass_hold`도 일반 이유를 냈다. `designation.py`, `field_evidence.py`, `inspection.py`, `stored_values.py`를 고쳤다. 다른 이유가 함께 있으면 일반 이유 그대로다.
- 양품 비교: `model_manifests.py`. 디스크에 남긴 해시는 바뀌지 않는다. 고친 양은 이 파일과 `designation.py`가 가장 크고, 전체는 여덟 파일이다.
- 이전 평가의 분류 보고서가 첫 장에 놓친 불량과 자동 합격을 적었다. 이제 적지 않으며, CSV에는 다시 평가할 이유 열이 생겼다(`report_tables.py`, `report_files.py`).
- 새로 평가한 보고서가 그 수치를 ‘학습 당시 이름표로 낸 값’이라고 했다(③ 위반). 문장을 뺐다(`report_first_page.py`, `report_tables.py`).

## 확인한 것과 남은 것
- 개발 서버(`mvr`), 파일마다 pytest 하나. `58f7effce4`에서 88개 파일을 시작해 86개가 끝났다: 3417 통과, 7 실패, 11 건너뜀, 26 예상된 실패. 위 열두 파일은 447건 모두 통과했다. 두 시간 제한으로 결과 수집이 끊겼다. 규칙을 깬 확인은 커밋하지 않은 임시 변경으로 했다.
- 결과를 못 본 파일: `test_verdict_enumeration`(약 88%까지 실패 없음), `test_one_verdict_at_every_exit`(약 95%까지 **실패 1건**, 사례 이름은 모름). 조정자의 지시로 끝냈다.
- 고친 실패 3건: `test_evaluation_identity_2026_12_29`의 `test_sixty_trainings_…`, `test_projection_uses_…`(`KeyError: 'task'`, 출발점에서도 실패, 대역에 `task` 기록)와 `test_good_label_readers_2026_12_24::test_every_reader_…`(`Extra items … _good_keys`, 내 변경 탓). `28de3e2ff3`에서 다시 돌려 71건, 5건 통과. 양품 사례 5건도 통과. 나머지 파일은 이 커밋에서 다시 돌리지 않았다.
- `test_crosscheck_labelask_2026_12_22::test_second_cutoff_does_not_erase_the_first_miss`: `FileNotFoundError … getitune-input.json`. 출발점에서도 실패. 고치지 않았다.
- `test_operations_stage2::test_a_b_a_holds_real_intake_paths[line]`: `KeyError: 'fieldAssignment'`. 출발점에서도 실패. 내 코드에서는 한 번 실패, 한 번 통과.
- `test_certifying_cohort_2026_12_22::test_a_one_button_detection_training_stores_what_it_measured_on_its_test_photos`(`None == 'test'`), `test_evaluation_sheet_basis::test_the_sheet_holds_until_the_kept_originals_were_read`(`'hold' == 'expandable'`): 한 번 실패, 다시 돌려 통과. 출발점에서는 한 번 돌려 통과. 원인은 밝히지 못했다.
- 바꾸지 않은 관찰: 새로 평가한 보고서는 ‘정답과 같게 분류한 사진’이 늘 ‘미측정’이고, 과검출과 불량 사진 수가 첫 수치에 없으며, 집계 근거가 ‘시험 사진 재평가 0장’이라고 나온다. 저장소 전체 시험은 돌리지 않았다.
