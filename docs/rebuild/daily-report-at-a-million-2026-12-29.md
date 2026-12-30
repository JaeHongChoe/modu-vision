# 100만 건 장부의 날짜별 판정 변화

30일을 열 때마다 운영 모델의 기록 480,927건을 본문부터 다시 읽었습니다. 기록마다 집계에 필요한 값만 따로 저장하자 개발 서버에서 조회 시간이 51~54초에서 0.93~1.19초로 줄었습니다. 화면·도우미·알림이 같은 방식으로 셉니다. 알림은 집계 뒤에만 쓰기 잠금을 잡습니다. 그사이 장부가 바뀌어도 읽은 알림을 한 번 기록하고, 그날을 대기열 끝에 넣어 다시 셉니다.

## 무엇을 저장하고 언제 다시 세는가

개발 서버 부하 32.14에서 100만 건 중 500,004건의 판정 항목을 합산했습니다. 건별 행은 0.405 / 0.335 / 0.395초, 날짜별 합계는 0.00025 / 0.00020 / 0.00020초였습니다. 날짜별 합계만으로는 정확한 중앙값을 구하거나 시간대가 바뀐 뒤 날짜를 다시 나누고 근거 사진을 순서대로 보일 수 없어 건별 행을 택했습니다.

|항목|기록에서 따로 저장하는 값|조회할 때 확인하는 값|
|---|---|---|
|수량·판정 순서·분류|시각, 모델, 집계 대상 여부, 판정, 분류 여부|운영 모델과 지정일, 시간대, 과거 검사의 분류 모드, 운영 추이의 다른 모델 수량|
|재검률·비교 가능 여부|모델의 재검, 자동 합격 여부와 근거, 합격 후보, 기준을 정하지 않는 모델 여부|변화 감시, 같은 사진의 불합격, 삭제된 검사, 배포판의 합격 제한|
|사람의 확인·번복·합격과 불합격 사이의 변경|판정자 구분, 확인·번복 여부와 변경 방향|두 번째 확인이나 외부 보류가 관련되면 본문과 현재 답변|
|점수·입력·알림|점수, 밝기·선명도·화소 수, 사진 식별 정보|중앙값, 평균, 학습 기준, 허용 범위, 장부 순서대로 근거 전체|
|읽을 수 없는 기록|시각과 읽기 실패 표시|모델에 관계없이 그날 한 번에 함께 세고 기록별로 한 번만 경고|

기존 색인 작업이 멈춘 위치부터 이어서 채우며, 완료 전에는 본문을 읽습니다. 이전 버전이 쓰거나 고친 행은 표시해 다시 읽습니다. 서버가 확인한 쓰기 외에 장부 파일 변경이 감지되면 재시작 전까지 본문을 읽습니다. 현재 판정 기준과 정상 이름표로 과거 예측을 바꾸지 않습니다. 자동 합격이 하루 내내 닫혔으면 합격 기준을 정하지 않는 모델을 포함해 재검률을 허용 범위와 비교하지 않습니다.

## 개발 서버 측정

공동 브랜치 병합 전 장부 복사본으로 대기열 밖에서 측정했습니다. FastAPI 경로에 프로젝트를 지정하고 응답 검증과 직렬화까지 쟀습니다. 단위는 초이며 괄호는 시작·종료 시점의 1분 부하 범위입니다.

|전체 건수·기간|변경 전|변경 후|
|---|---|---|
|10만·30일|3.644 / 3.928 / 3.724 (21.41~22.58)|0.114 / 0.089 / 0.090 (28.87)|
|10만·90일|4.245 / 4.328 / 4.927 (22.17~23.12)|0.097 / 0.107 / 0.096 (28.87)|
|100만·30일|54.134 / 52.409 / 50.762 (23.61~30.29)|1.191 / 0.934 / 0.992 (28.64~28.87)|
|100만·90일|49.541 / 47.448 / 49.734 (20.07~23.61)|0.971 / 1.087 / 1.061 (28.64)|

변경 전 100만 건의 첫 요청은 이전 장부를 여는 시간까지 517.952초(38.40→25.18)였습니다. 표는 그 뒤의 조회이며 100만 건 30일 세 번째는 시험에 보관한 이전 집계 함수를 같은 경로에서 실행했습니다. 네 조건 모두 알림이 없었고 생성 시각을 뺀 응답의 해시가 같았습니다.

초당 한 건씩 추가할 때(28.58~29.07) 100만 건의 30일은 1.737 / 1.089 / 1.010초, 90일은 1.718 / 1.711 / 1.104초였습니다. 10만 건은 최대 0.225초였습니다.

**목표를 넘긴 두 경우**가 있습니다. 장부를 열면서 쓰기도 시작한 첫 30일 요청은 7.45초(29.18~29.28)였습니다. 30일 내내 밝기 경보를 낸 경우 근거 480,927장(하루 최대 16,667장), 59,175,174바이트로 2.49~2.61초(30.50~30.60)였습니다. 같은 조건에서 10만 건은 0.456초(30.60)였습니다. 화면에서 8장씩 넘겨 볼 수 있어 목록을 자르지 않았습니다.

처음 2천 건씩 채울 때 10만 건에서 쓰기 잠금이 0.567초(32.41~33.60)까지 늘어 최대 천 건으로 줄였습니다. 부하 40에서 멈췄다가 10만 건은 60,002번째, 100만 건은 350,002번째 다음부터 재개했습니다. 이후 각각 41회와 651회 중 최장 0.087초와 0.162초(30.68~39.63)였습니다. 디스크 기록 대기까지 항상 0.25초 안에 끝난다고 보장할 수는 없습니다.

**연속 입력 중 알림(D1)**은 수정 전 매회 판정을 추가하면 40회 동안 0건이었습니다. 수정 후 개발 서버에서 사람 판정 3만 건과 두 번째 답변 1건을 두고 0.3초마다 판정을 예약하자 첫 회 4.34초에 알림 1건이 기록됐습니다(36.07~37.43). 첫 쓰기는 읽기가 끝나기까지 2.8초 기다린 뒤 밀린 입력이 이어졌습니다. 입력을 멈추고 한 번 더 집계하자 재집계할 날짜는 0건, 메일은 총 1건이었습니다.

## 확인 범위

- 병합 전후 개발 서버에서 각각 200개 시드로 장부와 설정을 직접 바꿨습니다. 시드마다 300단계, 매번 1·7·30일 전체 응답과 판정 순서를 비교해 각 18만 건이 일치했습니다. 병합 후에는 읽지 못한 기록과 합격 기준을 정하지 않는 모델을 포함했습니다. 가져오기·복원 등 각 화면의 절차 전체를 반복하지는 않았습니다.
- 정확히 일치하는 태그가 없어 origin/main의 888996cf5f로 새 장부를 열고 썼습니다. 불합격 변경이 다시 채우기 전후 모두 반영됐습니다.
- D1 수정 후 개발 서버 mvr 11개 파일은 477건 통과, 11건 실패, 예상한 실패 3건, 건너뜀 0건입니다. 파일별 통과 수는 test_drift_days 218, test_v2_drift 7, test_drift_gate 11, test_drift_watch 27, test_drift_hold_paths 4, test_drift_at_size 6, test_drift_and_cards 6, test_one_damaged_record 18, test_crosscheck_drift_merge 18(예상한 실패 3), test_v2_operation_trends 62, test_upgrade_changes 100입니다.
- 실패한 두 파일은 플러그인을 끄고도 같은 11건이 실패했습니다. 공동 브랜치의 1ff42fcb10에서 보류 해제 뒤에도 합격은 0건으로 기대하고, 자동 합격이 필요한 시험에서 이를 허용합니다. 같은 제품 코드에 이 시험 두 파일만 바꿔 mvr로 다시 실행하니 각각 7건과 72건 모두 통과했습니다.

<details>
<summary>병합 기준 3409cf90bd에서 가져온 시험 중 실패한 11건</summary>

```text
backend/tests/test_drift_at_size_2026_12_29.py::test_the_photos_of_an_inspection_go_back_in_groups[True]
backend/tests/test_v2_operation_trends.py::test_open_line_reviews_are_all_dates_excluding_trials_and_resolved_records
backend/tests/test_v2_operation_trends.py::test_search_matches_canonical_spellings_without_merging_records[False]
backend/tests/test_v2_operation_trends.py::test_search_matches_canonical_spellings_without_merging_records[True]
backend/tests/test_v2_operation_trends.py::test_fact_of_line_and_folder_records
backend/tests/test_v2_operation_trends.py::test_old_trends_backfill_line_reviews_once_without_recounting_or_stale_decisions
backend/tests/test_v2_operation_trends.py::test_a_pass_of_the_model_that_its_record_cannot_support_is_counted_and_found_as_its_row_reads[odd assignment]
backend/tests/test_v2_operation_trends.py::test_a_pass_of_the_model_that_its_record_cannot_support_is_counted_and_found_as_its_row_reads[odd line history]
backend/tests/test_v2_operation_trends.py::test_a_pass_of_the_model_that_its_record_cannot_support_is_counted_and_found_as_its_row_reads[odd history]
backend/tests/test_v2_operation_trends.py::test_previously_indexed_sorting_keeps_labels_and_pending_work_distinct
backend/tests/test_v2_operation_trends.py::test_uncertain_history_counts_each_decision_once_until_repaired
```

</details>

API 형식 두 종류와 도우미 지원 목록을 개발 서버에서 다시 생성하고 각각 `--check`로 확인했습니다. 변경은 없습니다. 이전 mvg 52540399768은 지시에 따라 취소했습니다. 새 호스팅 검사와 백엔드 전체 검사는 공동 브랜치에 맡겼고 화면은 바꾸지 않았습니다. 개발 서버에서 남은 작업이 없음을 확인하고 장부 복사본과 작업 폴더를 삭제했습니다.

별도 교차 검사에서 지적한 채우기 도중 백업·복원 시 행 번호 변경에 따른 누락 위험(D3), 장부 변경 감지로 인한 본문 재조회(D2), 읽는 중 추가 연결 대기(D4)는 이번 알림 수정 범위 밖이며 아직 확인이 필요합니다.
